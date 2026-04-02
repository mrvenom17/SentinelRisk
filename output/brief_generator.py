"""
Brief Generator Module

Purpose: Assemble intelligence briefs from all components.
Validates against schema and exports JSON + Markdown.
"""

import pandas as pd
import numpy as np
import json
from typing import Dict, List, Optional
from pathlib import Path
from datetime import datetime
import yaml


class BriefGenerator:
    """
    Generates intelligence briefs in JSON and Markdown formats.
    All briefs must conform to brief_schema.json.
    """
    
    def __init__(self, config_path: str = "config/settings.yaml",
                 schema_path: str = "output/brief_schema.json"):
        """Initialize with configuration and schema."""
        with open(config_path, 'r') as f:
            self.config = yaml.safe_load(f)
        
        with open(schema_path, 'r') as f:
            self.schema = json.load(f)
        
        self.lead_time_config = self.config.get('lead_time', {})
    
    def generate_briefs(self, confidence_df: pd.DataFrame,
                       explained_df: pd.DataFrame,
                       h3_col: str = 'h3_cell',
                       timestamp_col: str = 'timestamp',
                       watchlist_manager=None) -> List[Dict]:
        """
        Generate intelligence briefs for all flagged regions.
        
        Args:
            confidence_df: DataFrame from confidence_engine.py
            explained_df: DataFrame from explanation_engine.py
            h3_col: Name of H3 cell column
            timestamp_col: Name of timestamp column
        
        Returns:
            List of brief dictionaries conforming to schema
        """
        # Merge confidence and explanation data
        merged = pd.merge(
            confidence_df,
            explained_df,
            on=[h3_col, timestamp_col],
            how='left',
            suffixes=('', '_explained')
        )
        
        # Filter to flagged regions only
        flagged = merged[merged['risk_flag'] == True].copy()
        
        briefs = []
        
        for _, row in flagged.iterrows():
            brief = self._generate_single_brief(row, watchlist_manager)
            
            # Validate against schema
            if self._validate_brief(brief):
                briefs.append(brief)
            else:
                print(f"Warning: Brief for {row.get(h3_col)} failed validation")
        
        return briefs
    
    def _generate_single_brief(self, row: pd.Series, watchlist_manager=None) -> Dict:
        """Generate a single intelligence brief (Level-3 format)."""
        h3_cell = row.get('h3_cell', 'Unknown')
        timestamp = row.get('timestamp', datetime.now())
        
        # Get node info from watchlist
        if watchlist_manager:
            node_info = watchlist_manager.get_node_info(h3_cell)
            node_id = node_info.get('node_id', h3_cell)
            node_name = node_info.get('name', f'Node {h3_cell}')
            location = node_info.get('location', 'Unknown')
        else:
            node_id = h3_cell
            node_name = f'Node {h3_cell}'
            location = 'Unknown'
        
        # Get signal details
        signal_details = row.get('signal_details', [])
        signals = []
        contributing_signals = []
        
        for detail in signal_details:
            signal = {
                'signal': detail.get('signal', 'unknown'),
                'zscore': float(detail.get('zscore', 0.0)),
                'anomaly_level': detail.get('anomaly_level', 'normal')
            }
            
            if 'timestamp' in detail:
                signal['timestamp'] = detail['timestamp'].isoformat() if isinstance(detail['timestamp'], datetime) else str(detail['timestamp'])
            
            signals.append(signal)
            contributing_signals.append(detail.get('signal', 'unknown'))
        
        # LEVEL-3: Use posture instead of risk_type/lead_time
        brief = {
            'node_id': str(node_id),
            'node_name': node_name,
            'location': location,
            'posture': row.get('posture', 'NORMAL'),
            'oci': float(row.get('oci', 0.5)),
            'signals': signals,
            'contributing_signals': contributing_signals,
            'explanation': row.get('explanation', ''),
            'baseline_comparison': row.get('baseline_comparison', 'No baseline available'),
            'confidence': row.get('confidence', 'LOW'),
            'timestamp': timestamp.isoformat() if isinstance(timestamp, datetime) else str(timestamp)
        }
        
        return brief
    
    # LEVEL-3: Removed _estimate_lead_time - no prediction claims
    
    def _validate_brief(self, brief: Dict) -> bool:
        """
        Validate brief against schema.
        
        Returns True if valid, False otherwise.
        """
        # Check required fields
        required = self.schema.get('required', [])
        for field in required:
            if field not in brief:
                return False
        
        # Check enum values
        if 'posture' in brief:
            valid_postures = self.schema['properties']['posture']['enum']
            if brief['posture'] not in valid_postures:
                return False
        
        if 'confidence' in brief:
            valid_conf = self.schema['properties']['confidence']['enum']
            if brief['confidence'] not in valid_conf:
                return False
        
        return True
    
    def export_json(self, briefs: List[Dict], output_path: str):
        """Export briefs to JSON file."""
        Path(output_path).parent.mkdir(parents=True, exist_ok=True)
        
        with open(output_path, 'w') as f:
            json.dump(briefs, f, indent=2, default=str)
    
    def export_markdown(self, briefs: List[Dict], output_path: str):
        """Export briefs to Markdown file."""
        Path(output_path).parent.mkdir(parents=True, exist_ok=True)
        
        with open(output_path, 'w') as f:
            f.write("# SentinelGrid Intelligence Briefs\n\n")
            f.write(f"Generated: {datetime.now().isoformat()}\n\n")
            f.write(f"Total briefs: {len(briefs)}\n\n")
            f.write("---\n\n")
            
            for i, brief in enumerate(briefs, 1):
                f.write(f"## Brief {i}: {brief['node_name']} ({brief['node_id']})\n\n")
                f.write(f"**Location:** {brief['location']}\n\n")
                f.write(f"**Posture:** {brief['posture']}\n\n")
                f.write(f"**OCI:** {brief['oci']:.3f}\n\n")
                f.write(f"**Confidence:** {brief['confidence']}\n\n")
                f.write(f"**Timestamp:** {brief['timestamp']}\n\n")
                
                f.write("### Contributing Signals\n\n")
                for signal in brief['signals']:
                    f.write(f"- **{signal['signal']}**: {signal['zscore']:.2f}σ ({signal['anomaly_level']})\n")
                f.write("\n")
                
                f.write("### Explanation\n\n")
                f.write(f"{brief['explanation']}\n\n")
                
                f.write("### Baseline Comparison\n\n")
                f.write(f"{brief['baseline_comparison']}\n\n")
                
                f.write("---\n\n")


if __name__ == "__main__":
    # Example usage
    generator = BriefGenerator()
    
    # Create sample data
    confidence_df = pd.DataFrame({
        'h3_cell': ['a'],
        'timestamp': [datetime(2024, 1, 15)],
        'risk_flag': [True],
        'confidence': ['HIGH'],
        'regime_shift': [True]
    })
    
    explained_df = pd.DataFrame({
        'h3_cell': ['a'],
        'timestamp': [datetime(2024, 1, 15)],
        'risk_type': ['infra_risk'],
        'explanation': ['Region a shows abnormal temperature deviation (2.8σ, strong anomaly) combined with shipping slowdown (2.2σ, strong anomaly), diverging from its 3-year seasonal baseline. This pattern historically precedes infrastructure disruption.'],
        'decision_hint': ['Monitor infrastructure status and prepare contingency plans. Multiple converging signals indicate elevated risk.'],
        'signal_details': [[
            {'signal': 'temp_anomaly', 'zscore': 2.8, 'anomaly_level': 'strong', 'timestamp': datetime(2024, 1, 15)},
            {'signal': 'shipping_volume', 'zscore': 2.2, 'anomaly_level': 'strong', 'timestamp': datetime(2024, 1, 15)}
        ]]
    })
    
    briefs = generator.generate_briefs(confidence_df, explained_df)
    print(f"Generated {len(briefs)} briefs")
    
    generator.export_json(briefs, "output/briefs.json")
    generator.export_markdown(briefs, "output/briefs.md")
    print("Exported to output/briefs.json and output/briefs.md")

