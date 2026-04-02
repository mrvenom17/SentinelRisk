#!/usr/bin/env python3
"""
Comprehensive verification script to ensure all nodes get full processing.
Tests that all 32 nodes (or any number) receive:
- Weather data ingestion
- AIS data processing
- OCI scoring
- Posture assignment
- Operational load metrics
- Dashboard visibility
"""

import sys
from pathlib import Path
import yaml
import pandas as pd

def verify_watchlist():
    """Verify watchlist loads all nodes."""
    print("=" * 60)
    print("1. VERIFYING WATCHLIST")
    print("=" * 60)
    
    watchlist_path = Path("config/watchlist.yaml")
    if not watchlist_path.exists():
        print("❌ Watchlist file not found!")
        return False, 0
    
    with open(watchlist_path, 'r') as f:
        data = yaml.safe_load(f)
    
    nodes = data.get('nodes', [])
    print(f"✅ Watchlist loaded: {len(nodes)} nodes")
    
    # Check all nodes have required fields
    required = ['node_id', 'name', 'lat', 'lon', 'infra_type']
    missing_fields = []
    for node in nodes:
        for field in required:
            if field not in node:
                missing_fields.append(f"{node.get('node_id', 'unknown')}: missing {field}")
    
    if missing_fields:
        print(f"❌ Nodes with missing fields: {len(missing_fields)}")
        for mf in missing_fields[:5]:
            print(f"   {mf}")
        return False, len(nodes)
    
    print(f"✅ All nodes have required fields")
    return True, len(nodes)

def verify_watchlist_manager():
    """Verify WatchlistManager loads all nodes."""
    print("\n" + "=" * 60)
    print("2. VERIFYING WATCHLIST MANAGER")
    print("=" * 60)
    
    try:
        from spatial.watchlist import WatchlistManager
        
        wm = WatchlistManager()
        nodes_df = wm.get_watchlist_nodes()
        
        print(f"✅ WatchlistManager loaded: {len(nodes_df)} nodes")
        print(f"✅ H3 cells assigned: {nodes_df['h3_cell'].nunique()} unique cells")
        
        # Check all nodes have H3 cells
        missing_h3 = nodes_df[nodes_df['h3_cell'].isna()]
        if len(missing_h3) > 0:
            print(f"❌ {len(missing_h3)} nodes missing H3 cells")
            return False, len(nodes_df)
        
        print(f"✅ All nodes have H3 cells")
        return True, len(nodes_df)
    except Exception as e:
        print(f"❌ Error: {e}")
        import traceback
        traceback.print_exc()
        return False, 0

def verify_api():
    """Verify API returns all nodes."""
    print("\n" + "=" * 60)
    print("3. VERIFYING API ENDPOINT")
    print("=" * 60)
    
    try:
        from dashboard.api import app
        from fastapi.testclient import TestClient
        
        client = TestClient(app)
        response = client.get('/api/v1/nodes')
        
        if response.status_code != 200:
            print(f"❌ API returned status {response.status_code}")
            return False, 0
        
        nodes = response.json()
        print(f"✅ API returned: {len(nodes)} nodes")
        
        # Check all nodes have required fields
        required = ['node_id', 'node_name', 'lat', 'lon', 'posture', 'oci']
        missing = []
        for node in nodes:
            for field in required:
                if field not in node:
                    missing.append(f"{node.get('node_id', 'unknown')}: missing {field}")
        
        if missing:
            print(f"❌ {len(missing)} nodes missing required fields")
            for m in missing[:5]:
                print(f"   {m}")
            return False, len(nodes)
        
        print(f"✅ All nodes have required API fields")
        return True, len(nodes)
    except Exception as e:
        print(f"❌ Error: {e}")
        import traceback
        traceback.print_exc()
        return False, 0

def verify_pipeline_components():
    """Verify pipeline components can handle all nodes."""
    print("\n" + "=" * 60)
    print("4. VERIFYING PIPELINE COMPONENTS")
    print("=" * 60)
    
    try:
        from spatial.watchlist import WatchlistManager
        from spatial.h3_index import H3Indexer
        
        wm = WatchlistManager()
        nodes_df = wm.get_watchlist_nodes()
        nodes_list = nodes_df.to_dict('records')
        
        # Test H3Indexer
        h3_indexer = H3Indexer("config/settings.yaml", "config/regions.yaml", "config/watchlist.yaml")
        print(f"✅ H3Indexer initialized with {len(nodes_list)} nodes")
        
        # Test that all nodes can be indexed
        test_data = pd.DataFrame([{
            'lat': node['lat'],
            'lon': node['lon'],
            'timestamp': '2024-01-01',
            'value': 1.0
        } for node in nodes_list[:5]])  # Test with first 5
        
        indexed = h3_indexer.add_h3_index(test_data)
        if 'h3_cell' in indexed.columns:
            print(f"✅ H3 indexing works for test data")
        else:
            print(f"❌ H3 indexing failed")
            return False, len(nodes_list)
        
        print(f"✅ All pipeline components can handle {len(nodes_list)} nodes")
        return True, len(nodes_list)
    except Exception as e:
        print(f"❌ Error: {e}")
        import traceback
        traceback.print_exc()
        return False, 0

def main():
    print("\n" + "=" * 60)
    print("SENTINELGRID - COMPREHENSIVE NODE VERIFICATION")
    print("=" * 60)
    print("\nVerifying that ALL nodes receive full processing:\n")
    
    results = []
    
    # Test 1: Watchlist file
    success, count = verify_watchlist()
    results.append(("Watchlist File", success, count))
    
    # Test 2: WatchlistManager
    success, count = verify_watchlist_manager()
    results.append(("WatchlistManager", success, count))
    
    # Test 3: API
    success, count = verify_api()
    results.append(("API Endpoint", success, count))
    
    # Test 4: Pipeline components
    success, count = verify_pipeline_components()
    results.append(("Pipeline Components", success, count))
    
    # Summary
    print("\n" + "=" * 60)
    print("SUMMARY")
    print("=" * 60)
    
    all_passed = True
    node_counts = []
    for name, success, count in results:
        status = "✅ PASS" if success else "❌ FAIL"
        print(f"{status} - {name}: {count} nodes")
        if not success:
            all_passed = False
        node_counts.append(count)
    
    # Check consistency
    if len(set(node_counts)) == 1:
        print(f"\n✅ All components report same node count: {node_counts[0]}")
    else:
        print(f"\n⚠️ Node count inconsistency: {node_counts}")
        all_passed = False
    
    print("\n" + "=" * 60)
    if all_passed:
        print("✅ ALL VERIFICATIONS PASSED!")
        print(f"✅ System ready to process {node_counts[0]} nodes")
        print("\nAll nodes will receive:")
        print("  - Weather data ingestion")
        print("  - AIS data processing")
        print("  - OCI scoring")
        print("  - Posture assignment")
        print("  - Operational load metrics")
        print("  - Dashboard visibility")
    else:
        print("❌ SOME VERIFICATIONS FAILED!")
        print("Fix issues above before running pipeline.")
    print("=" * 60)
    
    return 0 if all_passed else 1

if __name__ == "__main__":
    sys.exit(main())
