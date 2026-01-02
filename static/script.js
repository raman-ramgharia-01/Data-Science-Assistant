class DataScienceChat {
    constructor() {
        this.baseUrl = window.location.origin;
        this.messagesContainer = document.getElementById('messages-container');
        this.userInput = document.getElementById('user-input');
        this.sendBtn = document.getElementById('send-btn');
        this.clearBtn = document.getElementById('clear-btn');
        this.welcomeMessage = document.getElementById('welcome-message');
        this.contextPanel = document.getElementById('context-panel');
        this.contextContent = document.getElementById('context-content');
        this.streamingToggle = document.getElementById('streaming-toggle');
        this.exampleButtons = document.querySelectorAll('.example-btn');
        
        this.isStreaming = true;
        this.isProcessing = false;
        this.currentEventSource = null;
        this.isContextOpen = false;

        this.init();
    }
    
    init() {
        this.setupEventListeners();
        this.setupTextarea();
        this.loadStats();
        

        // Initialize context panel as CLOSED by default
        this.contextContent.style.display = 'none';
        this.updateContextToggleIcon();
        
        // Configure marked.js
        marked.setOptions({
            breaks: true,
            gfm: true,
            headerIds: false
        });
    }
    
    setupEventListeners() {
        this.sendBtn.addEventListener('click', () => this.sendMessage());
        
        this.userInput.addEventListener('keydown', (e) => {
            if (e.key === 'Enter' && !e.shiftKey) {
                e.preventDefault();
                this.sendMessage();
            }
        });
        
        this.userInput.addEventListener('input', this.autoResizeTextarea.bind(this));
        this.clearBtn.addEventListener('click', () => this.clearChat());
        
        this.streamingToggle.addEventListener('change', (e) => {
            this.isStreaming = e.target.checked;
        });
        
        this.exampleButtons.forEach(btn => {
            btn.addEventListener('click', (e) => {
                const query = e.target.dataset.query;
                this.userInput.value = query;
                this.autoResizeTextarea();
                setTimeout(() => this.sendMessage(), 100);
            });
        });
        
        // Context panel toggle
        document.getElementById('context-toggle').addEventListener('click', () => {
            const isVisible = this.contextContent.style.display === 'block';
            this.contextContent.style.display = isVisible ? 'none' : 'block';
            const icon = document.querySelector('#context-toggle .fa-chevron-down');
            icon.style.transform = isVisible ? 'rotate(0deg)' : 'rotate(180deg)';
        });
    }
    
    autoResizeTextarea() {
        this.userInput.style.height = 'auto';
        this.userInput.style.height = Math.min(this.userInput.scrollHeight, 120) + 'px';
    }
    
    async sendMessage() {
        if (this.isProcessing) return;
        
        const query = this.userInput.value.trim();
        if (!query) return;
        
        // Add user message
        this.addMessage(query, 'user');
        this.userInput.value = '';
        this.autoResizeTextarea();
        
        // Hide welcome message
        if (this.welcomeMessage.style.display !== 'none') {
            this.welcomeMessage.style.display = 'none';
            this.messagesContainer.style.display = 'flex';
        }
        
        this.isProcessing = true;
        this.sendBtn.disabled = true;
        
        if (this.isStreaming) {
            await this.handleStreamingRequest(query);
        } else {
            await this.handleStandardRequest(query);
        }
        
        this.isProcessing = false;
        this.sendBtn.disabled = false;
        this.scrollToBottom();
    }
    
    async handleStreamingRequest(query) {
        // Close any existing connection
        if (this.currentEventSource) {
            this.currentEventSource.close();
        }
        
        // Show typing indicator
        const messageId = 'assistant-typing';
        this.showTypingIndicator(messageId);
        
        try {
            const response = await fetch(`${this.baseUrl}/ask`, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ query, streaming: true })
            });
            
            if (!response.ok) {
                throw new Error(`HTTP error! status: ${response.status}`);
            }
            
            // Remove typing indicator
            this.removeTypingIndicator(messageId);
            
            // Create assistant message container
            const assistantMessageId = `assistant-${Date.now()}`;
            this.addMessage('', 'assistant', assistantMessageId);
            
            // Parse Server-Sent Events
            const reader = response.body.getReader();
            const decoder = new TextDecoder();
            let buffer = '';
            let fullResponse = '';
            let retrievalInfo = null;
            
            while (true) {
                const { done, value } = await reader.read();
                if (done) break;
                
                buffer += decoder.decode(value, { stream: true });
                const lines = buffer.split('\n');
                buffer = lines.pop() || '';
                
                for (const line of lines) {
                    if (line.startsWith('data: ')) {
                        try {
                            const data = JSON.parse(line.substring(6));
                            
                            if (data.type === 'retrieval') {
                                retrievalInfo = data.data;
                                this.displayContext(retrievalInfo);
                            }
                            else if (data.type === 'content' && data.data.content) {
                                fullResponse += data.data.content;
                                this.updateMessage(assistantMessageId, fullResponse);
                            }
                            else if (data.type === 'error') {
                                this.updateMessage(assistantMessageId, 
                                    `Error: ${data.data.error || 'Unknown error'}`);
                            }
                            else if (data.type === 'complete') {
                                // Streaming complete
                                console.log('Streaming complete');
                            }
                        } catch (e) {
                            console.error('Error parsing SSE:', e, line);
                        }
                    }
                }
            }
            
        } catch (error) {
            console.error('Streaming error:', error);
            this.removeTypingIndicator(messageId);
            this.addMessage(`Error: ${error.message}`, 'assistant');
        }
    }
    
    async handleStandardRequest(query) {
        this.showTypingIndicator('assistant-typing');
        
        try {
            // Get retrieval info
            const retrievalResponse = await fetch(`${this.baseUrl}/retrieve`, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ query })
            });
            
            const retrievalInfo = await retrievalResponse.json();
            this.displayContext(retrievalInfo);
            
            // Get response
            const response = await fetch(`${this.baseUrl}/ask`, {
                method: 'POST',
                headers: { 'Content-Type': 'application/json' },
                body: JSON.stringify({ query, streaming: false })
            });
            
            const data = await response.json();
            
            this.removeTypingIndicator('assistant-typing');
            this.addMessage(data.response || 'No response received', 'assistant');
            
        } catch (error) {
            console.error('Request error:', error);
            this.removeTypingIndicator('assistant-typing');
            this.addMessage(`Error: ${error.message}`, 'assistant');
        }
    }
    
    addMessage(content, role, id = null) {
        const messageDiv = document.createElement('div');
        messageDiv.className = `message ${role}`;
        
        if (id) {
            messageDiv.id = id;
        }
        
        // Avatar
        const avatarDiv = document.createElement('div');
        avatarDiv.className = 'avatar';
        avatarDiv.innerHTML = role === 'user' 
            ? '<i class="fas fa-user"></i>' 
            : '<i class="fas fa-robot"></i>';
        
        // Content
        const contentDiv = document.createElement('div');
        contentDiv.className = 'message-content';
        
        if (role === 'assistant' && content) {
            contentDiv.innerHTML = marked.parse(content);
        } else {
            contentDiv.textContent = content;
        }
        
        messageDiv.appendChild(avatarDiv);
        messageDiv.appendChild(contentDiv);
        this.messagesContainer.appendChild(messageDiv);
        
        // Animation
        setTimeout(() => {
            messageDiv.style.opacity = '1';
            messageDiv.style.transform = 'translateY(0)';
        }, 10);
        
        this.scrollToBottom();
    }
    
    updateMessage(messageId, content) {
        const messageDiv = document.getElementById(messageId);
        if (messageDiv) {
            const contentDiv = messageDiv.querySelector('.message-content');
            if (contentDiv) {
                contentDiv.innerHTML = marked.parse(content);
                this.scrollToBottom();
            }
        }
    }
    
    showTypingIndicator(id) {
        const typingDiv = document.createElement('div');
        typingDiv.id = id;
        typingDiv.className = 'message assistant typing';
        typingDiv.innerHTML = `
            <div class="avatar">
                <i class="fas fa-robot"></i>
            </div>
            <div class="message-content">
                <div class="typing-indicator">
                    <span></span>
                    <span></span>
                    <span></span>
                </div>
            </div>
        `;
        
        this.messagesContainer.appendChild(typingDiv);
        this.scrollToBottom();
    }
    
    removeTypingIndicator(id) {
        const typingDiv = document.getElementById(id);
        if (typingDiv) {
            typingDiv.remove();
        }
    }
    
    displayContext(retrievalInfo) {
        if (!retrievalInfo || !retrievalInfo.chunks || retrievalInfo.chunks.length === 0) {
            this.contextContent.innerHTML = `
                <div class="context-item">
                    <div class="score">
                        <i class="fas fa-info-circle"></i>
                        No relevant documents found
                    </div>
                    <div class="text">Try rephrasing your question or ask about a different topic.</div>
                </div>
            `;
        } else {
            let html = `<div class="context-header-info">
                Found ${retrievalInfo.retrieved_count || retrievalInfo.chunks.length} relevant documents
            </div>`;
            
            retrievalInfo.chunks.forEach((chunk, index) => {
                const score = Math.round(chunk.score * 100);
                const scoreClass = score > 70 ? 'success' : score > 40 ? 'warning' : 'danger';
                
                html += `
                    <div class="context-item">
                        <div class="score">
                            <i class="fas fa-file-alt"></i>
                            Document #${chunk.index + 1}
                            <span class="score-badge score-${scoreClass}">
                                ${score}% match
                            </span>
                        </div>
                        <div class="text">${this.escapeHtml(chunk.text_preview)}</div>
                    </div>
                `;
            });
            
            this.contextContent.innerHTML = html;
        }
        
        this.contextContent.style.display = 'block';
        document.querySelector('#context-toggle .fa-chevron-down').style.transform = 'rotate(180deg)';
    }
    
    clearChat() {
        this.messagesContainer.innerHTML = '';
        this.contextContent.innerHTML = `
            <div class="loading-context">
                <div class="spinner"></div>
                <p>Waiting for query...</p>
            </div>
        `;
        this.contextContent.style.display = 'none';
        this.welcomeMessage.style.display = 'flex';
        this.messagesContainer.style.display = 'none';
        
        // Close any active stream
        if (this.currentEventSource) {
            this.currentEventSource.close();
            this.currentEventSource = null;
        }
    }
    
    async loadStats() {
        try {
            const response = await fetch(`${this.baseUrl}/stats`);
            const data = await response.json();
            
            const dataCount = document.getElementById('data-count');
            if (dataCount && data.data_points) {
                dataCount.textContent = `${data.data_points} documents`;
            }
        } catch (error) {
            console.error('Error loading stats:', error);
        }
    }
    
    scrollToBottom() {
        this.messagesContainer.scrollTop = this.messagesContainer.scrollHeight;
    }
    
    escapeHtml(text) {
        const div = document.createElement('div');
        div.textContent = text;
        return div.innerHTML;
    }
}

// Initialize on page load
document.addEventListener('DOMContentLoaded', () => {
    window.chatApp = new DataScienceChat();
});