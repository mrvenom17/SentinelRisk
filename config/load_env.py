"""
Environment Variable Loader

Loads environment variables from .env file at startup.
This ensures all API keys and configuration are available throughout the application.

Usage:
    from config.load_env import load_environment
    load_environment()
"""

import os
from pathlib import Path

def load_environment():
    """
    Load environment variables from .env file.
    
    Looks for .env file in:
    1. Current working directory
    2. Project root (parent of config/)
    3. User's home directory
    
    Returns True if .env file was found and loaded, False otherwise.
    """
    try:
        from dotenv import load_dotenv
        
        # Try multiple locations for .env file
        env_paths = [
            Path.cwd() / '.env',  # Current directory
            Path(__file__).parent.parent / '.env',  # Project root
            Path.home() / '.env',  # Home directory
        ]
        
        for env_path in env_paths:
            if env_path.exists():
                load_dotenv(dotenv_path=env_path, override=False)
                return True
        
        return False
    except ImportError:
        # python-dotenv not installed
        return False

# Auto-load on import (optional - can be disabled if needed)
# load_environment()
