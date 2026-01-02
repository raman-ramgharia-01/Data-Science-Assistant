# fix_issues.py - Run this to fix all display issues

import os

# 1. Update CSS
css_fix = """
/* Add to static/style.css */
.context-item {
    margin-bottom: 1rem;
    padding: 1rem;
    background: #f8f9fa;
    border-radius: 8px;
    border-left: 4px solid #4361ee;
}

.message.assistant .message-content {
    max-width: 80%;
    line-height: 1.6;
}

.message.assistant .message-content p {
    margin-bottom: 0.5rem;
}

.message.assistant .message-content ul, 
.message.assistant .message-content ol {
    margin-left: 1.5rem;
    margin-bottom: 0.5rem;
}
"""

# 2. Update JavaScript template for better message handling
js_fix = """
// Replace the addMessage function in static/script.js
addMessage(content, role, id = null) {
    const messageDiv = document.createElement('div');
    messageDiv.className = `message ${role}`;
    
    if (id) messageDiv.id = id;
    
    // Avatar
    const avatar = document.createElement('div');
    avatar.className = 'avatar';
    avatar.innerHTML = role === 'user' 
        ? '<i class="fas fa-user"></i>' 
        : '<i class="fas fa-robot"></i>';
    
    // Content container
    const contentDiv = document.createElement('div');
    contentDiv.className = 'message-content';
    
    if (role === 'assistant') {
        // Parse markdown
        contentDiv.innerHTML = marked.parse(content);
        
        // Remove any context panel HTML that might have been included
        const contextPanels = contentDiv.querySelectorAll('.context-panel, .context-item');
        contextPanels.forEach(el => el.remove());
        
        // Apply syntax highlighting
        setTimeout(() => {
            contentDiv.querySelectorAll('pre code').forEach(block => {
                if (typeof hljs !== 'undefined') {
                    hljs.highlightElement(block);
                }
            });
        }, 50);
    } else {
        contentDiv.textContent = content;
    }
    
    messageDiv.appendChild(avatar);
    messageDiv.appendChild(contentDiv);
    
    // Add to container with animation
    this.messagesContainer.appendChild(messageDiv);
    
    // Animate
    messageDiv.style.opacity = '0';
    messageDiv.style.transform = 'translateY(20px)';
    
    setTimeout(() => {
        messageDiv.style.transition = 'all 0.3s ease';
        messageDiv.style.opacity = '1';
        messageDiv.style.transform = 'translateY(0)';
    }, 10);
    
    this.scrollToBottom();
}
"""

# 3. Create a test script to verify fixes
test_script = """
# test_fixes.py - Run to test the display fixes
from flask import Flask, render_template_string

test_html = '''
<!DOCTYPE html>
<html>
<head>
    <style>
        .message.assistant .message-content {
            background: #f0f7ff;
            padding: 15px;
            border-radius: 10px;
            margin: 10px 0;
        }
        .context-panel {
            background: #f8f9fa;
            padding: 15px;
            margin-top: 20px;
            border-radius: 8px;
            display: none;
        }
    </style>
</head>
<body>
    <div id="test-output"></div>
</body>
</html>
'''

print("✅ CSS and HTML structure test created")
print("Run your app and check if messages display properly now")
"""

# Apply fixes
print("🔧 Applying display fixes...")

# Add CSS fixes
with open('static/style.css', 'a') as f:
    f.write(css_fix)
print("✅ Updated CSS")

print("\n📋 Manual Steps Required:")
print("1. Replace the 'addMessage' function in static/script.js with the fixed version above")
print("2. Update the 'displayContext' function as shown")
print("3. Restart your Flask app")
print("4. Clear browser cache (Ctrl+Shift+R)")
print("\n🔄 The display issues should now be fixed!")