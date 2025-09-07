#!/bin/bash
# Local Testing Script

echo "🧪 Testing local deployment..."

# Check if Redis is running
if ! redis-cli ping > /dev/null 2>&1; then
    echo "❌ Redis not running. Starting Redis..."
    if command -v docker &> /dev/null; then
        docker run -d -p 6379:6379 --name redis-test redis:alpine
        echo "✅ Redis started with Docker"
    else
        echo "❌ Please install Redis or Docker to run tests"
        exit 1
    fi
fi

# Check if Python dependencies are installed
if ! python -c "import fastapi" > /dev/null 2>&1; then
    echo "❌ Python dependencies not installed. Installing..."
    pip install -r requirements.txt
fi

# Check if Node.js dependencies are installed
if [ ! -d "node_modules" ]; then
    echo "❌ Node.js dependencies not installed. Installing..."
    npm install
fi

# Start services in background
echo "🚀 Starting services..."

# Start Python backend
echo "📦 Starting Python FastAPI backend..."
python main.py &
PYTHON_PID=$!

# Wait for Python to start
sleep 5

# Start Node.js Composio service
echo "📦 Starting Node.js Composio service..."
cd composio-triggers
npm run dev &
NODE_PID=$!
cd ..

# Wait for Node.js to start
sleep 5

# Test endpoints
echo "🔍 Testing endpoints..."

# Test Python app
echo "📊 Testing Python app..."
curl -s http://localhost:8000/api | jq '.' || echo "❌ Python app failed"

# Test Node.js app
echo "📊 Testing Node.js app..."
curl -s http://localhost:3000/health | jq '.' || echo "❌ Node.js app failed"

# Test signup page
echo "🔍 Testing signup page..."
curl -s -o /dev/null -w "%{http_code}" http://localhost:8000/signup | grep -q "200" && echo "✅ Signup page accessible" || echo "❌ Signup page failed"

# Test integrations page
echo "🔍 Testing integrations page..."
curl -s -o /dev/null -w "%{http_code}" http://localhost:8000/integrations | grep -q "200" && echo "✅ Integrations page accessible" || echo "❌ Integrations page failed"

echo "✅ Local testing complete!"
echo ""
echo "🌐 Your app is running at:"
echo "  - Python: http://localhost:8000"
echo "  - Node.js: http://localhost:3000"
echo "  - Signup: http://localhost:8000/signup"
echo "  - Integrations: http://localhost:8000/integrations"
echo ""
echo "Press Ctrl+C to stop all services"

# Wait for user to stop
wait
