#!/usr/bin/env bash
# Shavtzak - Setup and run script
# Creates a virtual environment, installs dependencies, and starts the Flask server.

set -euo pipefail

SCRIPT_DIR="$(cd "$(dirname "$0")" && pwd)"
VENV_DIR="${SCRIPT_DIR}/.venv"

echo "=== Shavtzak Setup ==="

# Create virtual environment if it doesn't exist
if [ ! -d "${VENV_DIR}" ]; then
    echo "Creating virtual environment..."
    python3 -m venv --system-site-packages "${VENV_DIR}"
fi

# Activate virtual environment
echo "Activating virtual environment..."
source "${VENV_DIR}/bin/activate"

# Install dependencies (skip if pip fails due to network issues)
echo "Installing dependencies..."
pip install -q -r "${SCRIPT_DIR}/requirements.txt" 2>/dev/null || {
    echo "Warning: pip install failed (network issue?). Continuing with existing packages..."
}

# Run the Flask application
echo ""
echo "=== Starting Shavtzak ==="
echo "URL: http://127.0.0.1:5000"
echo ""

cd "${SCRIPT_DIR}"
python app.py
