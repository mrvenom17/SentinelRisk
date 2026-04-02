"""
Report Export Module

Purpose: Export intelligence reports in various formats.
Supports JSON, Markdown, CSV, and summary statistics.
"""

import pandas as pd
import numpy as np
import json
from typing import Dict, List, Optional
from pathlib import Path
from datetime import datetime
import yaml


class ReportExporter:
    """
    Exports intelligence reports in multiple formats.
    """
    
    def __init__(self, config_path: str = "config/settings.yaml"):
        """Initialize with configuration."""
        with open(config_path, 'r') as f:
            self.config = yaml.safe_load(f)
        
        self.output_config = self.config.get('output', {})
        self.max_regions = self.output_config.get('max_regions_per_brief', 50)
    
    def export_summary(self, briefs: List[Dict], output_path: str):
        """
        Export summary statistics.
        
        Creates a summary of:
        - Total flagged regions
        - Risk type distribution
        - Confidence distribution
        - Signal frequency
        """
        summary = {
            'generated_at': datetime.now().isoformat(),
            'total_briefs': len(briefs),
            'risk_type_distribution': {},
            'confidence_distribution': {},
            'signal_frequency': {},
            'regions': []
        }
        
        # Count risk types
        for brief in briefs:
            risk_type = brief.get('risk_type', 'unknown')
            summary['risk_type_distribution'][risk_type] = \
                summary['risk_type_distribution'].get(risk_type, 0) + 1
        
        # Count confidence levels
        for brief in briefs:
            confidence = brief.get('confidence', 'LOW')
            summary['confidence_distribution'][confidence] = \
                summary['confidence_distribution'].get(confidence, 0) + 1
        
        # Count signal frequency
        for brief in briefs:
            for signal in brief.get('signals', []):
                signal_name = signal.get('signal', 'unknown')
                summary['signal_frequency'][signal_name] = \
                    summary['signal_frequency'].get(signal_name, 0) + 1
        
        # List regions
        summary['regions'] = [brief['region'] for brief in briefs]
        
        # Export
        Path(output_path).parent.mkdir(parents=True, exist_ok=True)
        with open(output_path, 'w') as f:
            json.dump(summary, f, indent=2, default=str)
    
    def export_csv(self, briefs: List[Dict], output_path: str):
        """Export briefs to CSV format (flattened)."""
        rows = []
        
        for brief in briefs:
            row = {
                'region': brief.get('region', ''),
                'risk_type': brief.get('risk_type', ''),
                'confidence': brief.get('confidence', ''),
                'lead_time_days': brief.get('lead_time_estimate_days', 0),
                'timestamp': brief.get('timestamp', ''),
                'regime_shift': brief.get('regime_shift', False),
                'regime_type': brief.get('regime_type', ''),
                'explanation': brief.get('explanation', ''),
                'decision_hint': brief.get('decision_hint', ''),
                'signal_count': len(brief.get('signals', []))
            }
            
            # Add signal details
            for i, signal in enumerate(brief.get('signals', [])):
                row[f'signal_{i+1}_name'] = signal.get('signal', '')
                row[f'signal_{i+1}_zscore'] = signal.get('zscore', 0.0)
                row[f'signal_{i+1}_level'] = signal.get('anomaly_level', '')
            
            rows.append(row)
        
        df = pd.DataFrame(rows)
        Path(output_path).parent.mkdir(parents=True, exist_ok=True)
        df.to_csv(output_path, index=False)
    
    def export_regional_summary(self, briefs: List[Dict], output_path: str):
        """Export regional summary grouped by region."""
        regional_data = {}
        
        for brief in briefs:
            region = brief.get('region', 'Unknown')
            
            if region not in regional_data:
                regional_data[region] = {
                    'region': region,
                    'risk_count': 0,
                    'risk_types': [],
                    'max_confidence': 'LOW',
                    'latest_timestamp': None,
                    'signals': set()
                }
            
            regional_data[region]['risk_count'] += 1
            regional_data[region]['risk_types'].append(brief.get('risk_type', 'unknown'))
            
            # Update max confidence
            conf = brief.get('confidence', 'LOW')
            conf_order = {'LOW': 1, 'MEDIUM': 2, 'HIGH': 3}
            current_max = regional_data[region]['max_confidence']
            if conf_order.get(conf, 0) > conf_order.get(current_max, 0):
                regional_data[region]['max_confidence'] = conf
            
            # Update latest timestamp
            timestamp = brief.get('timestamp', '')
            if timestamp and (not regional_data[region]['latest_timestamp'] or 
                            timestamp > regional_data[region]['latest_timestamp']):
                regional_data[region]['latest_timestamp'] = timestamp
            
            # Collect signals
            for signal in brief.get('signals', []):
                regional_data[region]['signals'].add(signal.get('signal', ''))
        
        # Convert to list and format
        summary_list = []
        for region, data in regional_data.items():
            summary_list.append({
                'region': data['region'],
                'risk_count': data['risk_count'],
                'risk_types': list(set(data['risk_types'])),
                'max_confidence': data['max_confidence'],
                'latest_timestamp': data['latest_timestamp'],
                'unique_signals': list(data['signals'])
            })
        
        # Export
        Path(output_path).parent.mkdir(parents=True, exist_ok=True)
        with open(output_path, 'w') as f:
            json.dump(summary_list, f, indent=2, default=str)


if __name__ == "__main__":
    # Example usage
    exporter = ReportExporter()
    
    briefs = [
        {
            'region': 'a',
            'risk_type': 'infra_risk',
            'confidence': 'HIGH',
            'lead_time_estimate_days': 14,
            'signals': [
                {'signal': 'temp_anomaly', 'zscore': 2.8, 'anomaly_level': 'strong'}
            ],
            'explanation': 'Test explanation',
            'decision_hint': 'Test hint',
            'timestamp': datetime.now().isoformat()
        }
    ]
    
    exporter.export_summary(briefs, "output/summary.json")
    exporter.export_csv(briefs, "output/briefs.csv")
    exporter.export_regional_summary(briefs, "output/regional_summary.json")
    print("Exported reports")

