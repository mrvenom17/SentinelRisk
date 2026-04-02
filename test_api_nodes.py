#!/usr/bin/env python3
"""
Quick test script to verify API returns all 20 nodes.
Run this before checking the frontend.
"""

import requests
import json

API_BASE = "http://localhost:8000/api/v1"

def test_nodes_endpoint():
    """Test the /nodes endpoint"""
    try:
        response = requests.get(f"{API_BASE}/nodes", timeout=5)
        print(f"Status Code: {response.status_code}")
        
        if response.status_code == 200:
            nodes = response.json()
            print(f"\n✅ API returned {len(nodes)} nodes")
            
            if len(nodes) == 20:
                print("✅ All 20 nodes present!")
            else:
                print(f"⚠️  Expected 20 nodes, got {len(nodes)}")
            
            # Check for all expected node IDs
            expected_ids = [
                'SIN-001', 'HKG-001', 'BKK-001', 'JKT-001', 'MNL-001',
                'KL-001', 'TPE-001', 'SHA-001', 'GZ-001', 'SHE-001',
                'LAX-001', 'LGB-001', 'PAN-001', 'BOM-001', 'HOU-001',
                'STS-001', 'ADN-001', 'SUD-001', 'SUE-001', 'RTM-001'
            ]
            
            node_ids = [n['node_id'] for n in nodes]
            missing = [eid for eid in expected_ids if eid not in node_ids]
            
            if missing:
                print(f"\n❌ Missing nodes: {missing}")
            else:
                print("\n✅ All expected node IDs present")
            
            # Show first 3 nodes as sample
            print("\nSample nodes (first 3):")
            for node in nodes[:3]:
                print(f"  {node['node_id']}: {node['node_name']} ({node['lat']}, {node['lon']})")
            
            return len(nodes) == 20
        else:
            print(f"❌ API returned status {response.status_code}")
            print(f"Response: {response.text}")
            return False
            
    except requests.exceptions.ConnectionError:
        print("❌ Cannot connect to API. Is the server running?")
        print("   Start with: cd dashboard && uvicorn api:app --reload --port 8000")
        return False
    except Exception as e:
        print(f"❌ Error: {e}")
        return False

if __name__ == "__main__":
    print("Testing SentinelGrid API /nodes endpoint...")
    print("=" * 50)
    success = test_nodes_endpoint()
    print("=" * 50)
    if success:
        print("\n✅ API test passed! Frontend should show all 20 nodes.")
    else:
        print("\n❌ API test failed. Fix API issues before checking frontend.")
    exit(0 if success else 1)
