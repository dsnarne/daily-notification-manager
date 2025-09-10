#!/bin/bash

# Start development environment for Composio triggers

echo "🚀 Starting Composio Triggers Development Environment"

# Check if .env exists
if [ ! -f .env ]; then
    echo "⚠️  .env file not found. Copying from env.example..."
    cp env.example .env
    echo "📝 Please update .env with your configuration"
fi

# Install dependencies if node_modules doesn't exist
if [ ! -d "node_modules" ]; then
    echo "📦 Installing dependencies..."
    npm install
fi

# Run database migrations
echo "🗄️  Running database migrations..."
npm run migrate

# Start services in background
echo "🌐 Starting webhook server..."
npm run dev &
SERVER_PID=$!

# Wait a moment for server to start
sleep 3

echo "👷 Starting event consumer worker..."
npm run worker &
WORKER_PID=$!

echo "✅ Services started!"
echo "📊 Webhook server: http://localhost:3000"
echo "🔗 Webhook endpoint: http://localhost:3000/composio/triggers"
echo "📈 Health check: http://localhost:3000/health"
echo ""
echo "Press Ctrl+C to stop all services"

# Function to cleanup on exit
cleanup() {
    echo ""
    echo "🛑 Stopping services..."
    kill $SERVER_PID $WORKER_PID 2>/dev/null
    echo "✅ Services stopped"
    exit 0
}

# Set up signal handlers
trap cleanup SIGINT SIGTERM

# Wait for processes
wait
