#!/bin/bash
# Install frontend dependencies
# This script installs react-scripts and other required dependencies

echo "Installing frontend dependencies..."
cd "$(dirname "$0")"

# Install all dependencies
npm install

# Specifically ensure react-scripts is installed
if [ ! -d "node_modules/react-scripts" ]; then
    echo "Installing react-scripts..."
    npm install react-scripts --save-dev
fi

echo "Frontend dependencies installed successfully!"
