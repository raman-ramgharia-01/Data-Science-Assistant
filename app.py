import os
import json
import time
from datetime import datetime
from functools import lru_cache
from typing import List, Dict, Any, Generator
import pandas as pd
import numpy as np
import joblib
from sentence_transformers import SentenceTransformer
from sklearn.preprocessing import normalize
from sklearn.metrics.pairwise import cosine_similarity
from groq import Groq
from flask import Flask, render_template, request, Response, jsonify, stream_with_context
from flask_cors import CORS
from dotenv import load_dotenv
import threading

# Load environment variables
load_dotenv()

app = Flask(__name__)
app.secret_key = os.getenv("FLASK_SECRET", "data-science-rag-secret")
CORS(app)

# Configuration
class Config:
    EMBEDDING_MODEL = "all-MiniLM-L6-v2"
    GROQ_MODEL = "llama-3.3-70b-versatile"
    TOP_K_RESULTS = 5
    SIMILARITY_THRESHOLD = 0.3
    CACHE_SIZE = 100

class RAGSystem:
    def __init__(self):
        self.config = Config()
        self.embedding_model = SentenceTransformer(self.config.EMBEDDING_MODEL)
        
        # Get API key safely
        api_key = os.getenv("GROQ_API_KEY")
        if not api_key:
            raise ValueError("GROQ_API_KEY not found in environment variables")
        
        self.groq_client = Groq(api_key=api_key)
        self.df = None
        self.load_data()
        
    def load_data(self):
        """Load the preprocessed data"""
        try:
            self.df = joblib.load('normalize_data.joblib')
            print(f"✅ Loaded DataFrame with shape: {self.df.shape}")
        except FileNotFoundError:
            print("❌ Data file not found")
            self.df = pd.DataFrame()
    
    @lru_cache(maxsize=Config.CACHE_SIZE)
    def get_query_embedding(self, query: str) -> np.ndarray:
        """Get embedding for query with caching"""
        embedding = self.embedding_model.encode(query)
        normalized = normalize(embedding.reshape(1, -1), norm='max')[0]
        return normalized
    
    def retrieve_context(self, query: str) -> Dict[str, Any]:
        """Retrieve relevant context for the query"""
        if self.df.empty or 'embedding' not in self.df.columns:
            return {
                "context": "", 
                "chunks": [], 
                "scores": [],
                "has_context": False,
                "total_docs": 0
            }
        
        try:
            # Get query embedding
            query_embedding = self.get_query_embedding(query)
            
            # Calculate similarities
            embeddings = np.stack(self.df['embedding'].values)
            similarities = cosine_similarity(
                query_embedding.reshape(1, -1), 
                embeddings
            )[0]
            
            # Get top results above threshold
            top_indices = np.where(similarities >= self.config.SIMILARITY_THRESHOLD)[0]
            if len(top_indices) == 0:
                # Fallback: get top K results anyway
                top_k = min(self.config.TOP_K_RESULTS, len(similarities))
                top_indices = similarities.argsort()[-top_k:][::-1]
            else:
                top_indices = top_indices[similarities[top_indices].argsort()[::-1]]
                top_indices = top_indices[:self.config.TOP_K_RESULTS]
            
            # Build context
            context_parts = []
            chunks_info = []
            
            for idx in top_indices:
                score = float(similarities[idx])
                text = str(self.df.iloc[idx]['text'])
                
                # Clean and truncate text
                clean_text = ' '.join(text.split()[:150])  # First 150 words
                if len(text) > len(clean_text):
                    clean_text += "..."
                
                context_parts.append(f"[Document {idx + 1} | Relevance: {score:.2f}]\n{text}")
                chunks_info.append({
                    "index": int(idx),
                    "score": score,
                    "text_preview": clean_text,
                    "full_length": len(text)
                })
            
            return {
                "context": "\n\n".join(context_parts),
                "chunks": chunks_info,
                "scores": [float(s) for s in similarities[top_indices]],
                "has_context": len(context_parts) > 0,
                "total_docs": len(self.df),
                "retrieved_count": len(top_indices)
            }
            
        except Exception as e:
            print(f"Error in retrieve_context: {e}")
            return {
                "context": f"Error retrieving context: {str(e)}",
                "chunks": [],
                "scores": [],
                "has_context": False,
                "total_docs": 0,
                "retrieved_count": 0
            }
    
    def generate_streaming_response(self, query: str, context: str) -> Generator[str, None, None]:
        """Generate streaming response from Groq with proper error handling"""
        try:
            # Build prompt
            if not context or "Error retrieving" in context:
                prompt = f"""QUESTION: {query}

NOTE: No relevant context was found in the knowledge base for this question.

RESPONSE: I don't have specific information about "{query}" in my current knowledge base."""
            else:
                prompt = f"""QUESTION: {query}

RELEVANT CONTEXT FROM KNOWLEDGE BASE:
{context}

INSTRUCTIONS:
1. Answer based ONLY on the provided context
2. If the context doesn't contain the answer, say so clearly
3. Be concise and factual
4. Format with clear paragraphs

ANSWER:"""
            
            # Create messages
            messages = [
                {
                    "role": "system",
                    "content": "You are a Data Science expert assistant. Provide accurate, helpful answers."
                },
                {
                    "role": "user",
                    "content": prompt
                }
            ]
            
            # Stream the response with timeout
            stream = self.groq_client.chat.completions.create(
                messages=messages,
                model=self.config.GROQ_MODEL,
                temperature=0.2,
                max_tokens=800,
                stream=True,
                timeout=30  # 30 second timeout
            )
            
            # Stream chunks
            for chunk in stream:
                if chunk.choices[0].delta.content:
                    yield json.dumps({
                        "content": chunk.choices[0].delta.content,
                        "error": None
                    })
            
            # Send completion marker
            yield json.dumps({
                "content": "",
                "complete": True,
                "error": None
            })
            
        except Exception as e:
            print(f"Error in generate_streaming_response: {e}")
            yield json.dumps({
                "content": "",
                "error": f"Error generating response: {str(e)}",
                "complete": True
            })
    
    def generate_standard_response(self, query: str, context: str) -> str:
        """Generate standard (non-streaming) response"""
        try:
            if not context or "Error retrieving" in context:
                prompt = f"QUESTION: {query}\n\nI don't have information about this topic in my knowledge base."
            else:
                prompt = f"""Based on this context: {context[:1000]}...

                Answer this question: {query}

                If the context doesn't contain the answer, say: "I don't have enough information about this topic."""
            
            messages = [
                {
                    "role": "system",
                    "content": "You are a helpful Data Science assistant."
                },
                {
                    "role": "user",
                    "content": prompt
                }
            ]
            
            response = self.groq_client.chat.completions.create(
                messages=messages,
                model=self.config.GROQ_MODEL,
                temperature=0.3,
                max_tokens=500,
                timeout=30
            )
            
            return response.choices[0].message.content
            
        except Exception as e:
            return f"Error generating response: {str(e)}"

# Initialize RAG system
try:
    rag_system = RAGSystem()
    print("✅ RAG System initialized successfully")
except Exception as e:
    print(f"❌ Failed to initialize RAG System: {e}")
    rag_system = None

# Flask Routes
@app.route('/')
def index():
    """Render the main chat interface"""
    return render_template('index.html')

@app.route('/ask', methods=['POST'])
def ask_question():
    """Handle question asking with streaming"""
    if rag_system is None:
        return jsonify({"error": "RAG system not initialized"}), 500
    
    data = request.json
    query = data.get('query', '').strip()
    streaming = data.get('streaming', True)
    
    if not query:
        return jsonify({"error": "No query provided"}), 400
    
    # Retrieve relevant context
    retrieval_result = rag_system.retrieve_context(query)
    
    if streaming:
        # Return streaming response
        def generate():
            try:
                # First send retrieval info
                yield f"data: {json.dumps({'type': 'retrieval', 'data': retrieval_result})}\n\n"
                
                # Then stream the response
                for chunk in rag_system.generate_streaming_response(query, retrieval_result["context"]):
                    yield f"data: {json.dumps({'type': 'content', 'data': json.loads(chunk)})}\n\n"
                
                # Send completion
                yield f"data: {json.dumps({'type': 'complete', 'data': {}})}\n\n"
                
            except Exception as e:
                yield f"data: {json.dumps({'type': 'error', 'data': {'error': str(e)}})}\n\n"
        
        return Response(
            stream_with_context(generate()),
            mimetype='text/event-stream',
            headers={
                'Cache-Control': 'no-cache',
                'Connection': 'keep-alive',
                'X-Accel-Buffering': 'no'
            }
        )
    else:
        # Return standard response
        response = rag_system.generate_standard_response(query, retrieval_result["context"])
        return jsonify({
            "response": response,
            "retrieval_info": retrieval_result
        })

@app.route('/retrieve', methods=['POST'])
def retrieve_only():
    """Retrieve context without generating response"""
    if rag_system is None:
        return jsonify({"error": "RAG system not initialized"}), 500
    
    data = request.json
    query = data.get('query', '').strip()
    
    if not query:
        return jsonify({"error": "No query provided"}), 400
    
    retrieval_result = rag_system.retrieve_context(query)
    return jsonify(retrieval_result)

@app.route('/stats', methods=['GET'])
def get_stats():
    """Get system statistics"""
    if rag_system is None:
        return jsonify({
            "status": "error",
            "message": "RAG system not initialized"
        }), 500
    
    return jsonify({
        "status": "operational",
        "data_points": len(rag_system.df) if rag_system.df is not None else 0,
        "embedding_model": rag_system.config.EMBEDDING_MODEL,
        "llm_model": rag_system.config.GROQ_MODEL,
        "timestamp": datetime.now().isoformat()
    })

@app.route('/knowledge-base', methods=['GET'])
def knowledge_base():
    """Show what's in the knowledge base"""
    if rag_system is None:
        return jsonify({"error": "RAG system not initialized"}), 500
    
    try:
        df = rag_system.df
        sample_texts = []
        
        for i in range(min(10, len(df))):
            text = str(df.iloc[i]['text'])
            sample_texts.append({
                "id": i,
                "preview": text[:200] + "..." if len(text) > 200 else text,
                "length": len(text)
            })
        
        return jsonify({
            "total_documents": len(df),
            "sample_documents": sample_texts,
            "has_embeddings": 'embedding' in df.columns
        })
        
    except Exception as e:
        return jsonify({"error": str(e)}), 500

# Health check endpoint
@app.route('/health')
def health():
    status = "healthy" if rag_system is not None else "degraded"
    return jsonify({
        "status": status,
        "timestamp": datetime.now().isoformat(),
        "rag_system": rag_system is not None
    })

@app.route('/test-stream')
def test_stream():
    """Test endpoint for streaming"""
    def generate():
        for i in range(5):
            yield f"data: Test message {i}\n\n"
            time.sleep(1)
        yield "data: DONE\n\n"
    
    return Response(generate(), mimetype='text/event-stream')

if __name__ == '__main__':
    # Run the Flask app with better error handling
    try:
        port = int(os.getenv("PORT", 5000))
        print(f"🚀 Starting Data Science RAG Assistant on http://localhost:{port}")
        app.run(
            host='0.0.0.0',
            port=port,
            debug=False,  
            threaded=True
        )
    except Exception as e:
        print(f"❌ Failed to start server: {e}")
