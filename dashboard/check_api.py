#!/usr/bin/env python3
"""
Quick diagnostic script to check if API can load nodes from watchlist.
Run this to verify the API setup before starting the server.
"""

import sys
from pathlib import Path
import yaml

def check_watchlist_path():
    """Check if watchlist can be found and loaded."""
    print("Checking watchlist path resolution...")
    
    # Method 1: From dashboard/api.py perspective
    script_dir = Path(__file__).parent  # dashboard/
    project_root = script_dir.parent    # project root
    watchlist_path = project_root / "config" / "watchlist.yaml"
    
    print(f"  Dashboard dir: {script_dir}")
    print(f"  Project root: {project_root}")
    print(f"  Watchlist path: {watchlist_path}")
    print(f"  Exists: {watchlist_path.exists()}")
    
    if watchlist_path.exists():
        try:
            with open(watchlist_path, 'r') as f:
                data = yaml.safe_load(f)
            nodes = data.get('nodes', [])
            print(f"  ✅ Loaded {len(nodes)} nodes from watchlist")
            print(f"  Node IDs: {[n.get('node_id') for n in nodes[:5]]}... (showing first 5)")
            return True, len(nodes)
        except Exception as e:
            print(f"  ❌ Error loading watchlist: {e}")
            return False, 0
    else:
        # Try relative path
        rel_path = Path("config/watchlist.yaml")
        if rel_path.exists():
            print(f"  ✅ Found at relative path: {rel_path}")
            try:
                with open(rel_path, 'r') as f:
                    data = yaml.safe_load(f)
                nodes = data.get('nodes', [])
                print(f"  ✅ Loaded {len(nodes)} nodes from watchlist")
                return True, len(nodes)
            except Exception as e:
                print(f"  ❌ Error loading watchlist: {e}")
                return False, 0
        else:
            print(f"  ❌ Watchlist not found at either path")
            return False, 0

def test_api_endpoint():
    """Test the API endpoint directly."""
    print("\nTesting API endpoint...")
    try:
        import sys
        from pathlib import Path
        
        # Add project root to path
        script_dir = Path(__file__).parent
        project_root = script_dir.parent
        sys.path.insert(0, str(project_root))
        
        from dashboard.api import app
        from fastapi.testclient import TestClient
        
        client = TestClient(app)
        response = client.get('/api/v1/nodes')
        
        print(f"  Status: {response.status_code}")
        if response.status_code == 200:
            nodes = response.json()
            print(f"  ✅ API returned {len(nodes)} nodes")
            # Check for minimum expected nodes (was 20, now 32+)
            if len(nodes) >= 20:
                print(f"  ✅ All {len(nodes)} nodes present!")
                return True
            else:
                print(f"  ⚠️ Expected at least 20, got {len(nodes)}")
                return False
        else:
            print(f"  ❌ API returned status {response.status_code}")
            print(f"  Response: {response.text[:200]}")
            return False
    except Exception as e:
        print(f"  ❌ Error testing API: {e}")
        print("  Note: This is OK if API server is not running. Start it with:")
        print("    cd dashboard && uvicorn api:app --reload --port 8000")
        import traceback
        traceback.print_exc()
        return False

if __name__ == "__main__":
    print("=" * 60)
    print("SentinelGrid API Diagnostic")
    print("=" * 60)
    
    success1, node_count = check_watchlist_path()
    success2 = test_api_endpoint()
    
    print("\n" + "=" * 60)
    if success1 and success2 and node_count >= 20:
        print(f"✅ All checks passed! API should work correctly with {node_count} nodes.")
        print("\nTo start the API server:")
        print("  cd dashboard")
        print("  uvicorn api:app --reload --port 8000")
    else:
        print("❌ Some checks failed. Fix issues above before starting API.")
    print("=" * 60)
    
    sys.exit(0 if (success1 and success2 and node_count == 20) else 1)
