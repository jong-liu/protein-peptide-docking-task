#!/bin/bash
# Start Protein-Peptide Docking Platform API Server

set -e

# Load environment variables
if [ -f .env ]; then
    export $(cat .env | grep -v '#' | xargs)
else
    echo "⚠️  .env file not found. Creating from .env.example..."
    cp .env.example .env
    echo "Please edit .env with your configuration, then run again."
    exit 1
fi

# Check Python
if ! command -v python &> /dev/null; then
    echo "❌ Python not found"
    exit 1
fi

echo "🚀 Starting API server..."
echo "   Host: ${HOST:-127.0.0.1}"
echo "   Port: ${PORT:-5000}"
echo "   JWT Secret: ${JWT_SECRET:0:10}..."

# Create directories if needed
mkdir -p ./logs ./jobs ./results ./backend/data

# Start server
python backend/api_server.py
