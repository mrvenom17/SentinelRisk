"""
Explanation Engine Module

Purpose: Generate human-readable explanations for every flagged region.
Template-driven - no LLM creativity. Every explanation must be traceable.
"""

import pandas as pd
import numpy as np
from typing import Dict, List, Optional
import yaml
from datetime import datetime


class ExplanationEngine:
    """
    Generates explainable intelligence briefs for flagged regions.
    All explanations are template-based and traceable to source data.
    """
    
    def __init__(self, config_path: str = "config/settings.yaml"):
        """Initialize with configuration."""
        with open(config_path, 'r') as f:
            self.config = yaml.safe_load(f)
        
        self.signal_categories = self.config.get('signal_categories', {})
    
    def generate_explanations(self, fused_df: pd.DataFrame,
                             anomaly_scores_df: pd.DataFrame,
                             baselines_df: pd.DataFrame,
                             h3_col: str = 'h3_cell',
                             timestamp_col: str = 'timestamp') -> pd.DataFrame:
        """
        Generate explanations for all flagged regions.
        
        Args:
            fused_df: DataFrame from signal_fusion.py with risk flags
            anomaly_scores_df: DataFrame from anomaly_scores.py
            baselines_df: DataFrame from baselines.py
            h3_col: Name of H3 cell column
            timestamp_col: Name of timestamp column
        
        Returns:
            DataFrame with explanation text added
        """
        explained = fused_df.copy()
        
        # Merge with anomaly scores for details
        explained = pd.merge(
            explained,
            anomaly_scores_df,
            on=[h3_col, timestamp_col],
            how='left',
            suffixes=('', '_score')
        )
        
        explanations = []
        
        for _, row in explained.iterrows():
            if not row.get('risk_flag', False):
                explanations.append("")
                continue
            
            explanation = self._generate_single_explanation(row, baselines_df)
            explanations.append(explanation)
        
        explained['explanation'] = explanations
        
        return explained
    
    def _build_operational_context(self, load_index: float, flow_index: float,
                                   wait_pressure: float, posture: str) -> str:
        """
        Build operational context explanation.
        
        Explains:
        - Load state (busy vs normal)
        - Wait state (elevated vs normal)
        - Flow continuity (healthy vs degrading)
        - Why congestion is or is not a problem
        """
        context_parts = []
        
        # Load state
        if load_index > 1.5:
            context_parts.append(f"operational load is elevated ({load_index:.1f}x baseline)")
        elif load_index < 0.8:
            context_parts.append(f"operational load is below normal ({load_index:.1f}x baseline)")
        else:
            context_parts.append("operational load is normal")
        
        # Flow continuity
        if flow_index >= 0.8:
            context_parts.append("flow continuity is healthy (departures ≈ arrivals)")
        elif flow_index >= 0.7:
            context_parts.append("flow continuity is slightly degraded")
        elif flow_index >= 0.3:
            context_parts.append("flow continuity is degraded (departures < arrivals)")
        else:
            context_parts.append("flow continuity has collapsed (severe departure deficit)")
        
        # Wait pressure
        if wait_pressure > 1.5:
            context_parts.append("waiting pressure is significantly elevated")
        elif wait_pressure > 1.0:
            context_parts.append("waiting pressure is elevated")
        elif wait_pressure < -1.0:
            context_parts.append("waiting pressure is below normal")
        else:
            context_parts.append("waiting pressure is normal")
        
        # Combine into explanation
        if len(context_parts) == 0:
            return "Operational conditions are within normal parameters."
        
        explanation = f"Current operational state: {', '.join(context_parts)}."
        
        # Add interpretation based on posture
        if posture == 'NORMAL':
            if load_index > 1.5 and flow_index >= 0.8:
                explanation += " Port is busy but functioning normally with healthy flow."
            else:
                explanation += " Operations are within normal parameters."
        elif posture == 'WATCH':
            if load_index > 1.5 and wait_pressure > 1.0 and flow_index >= 0.7:
                explanation += " Port is under operational pressure but flow remains intact."
            else:
                explanation += " Elevated conditions observed, monitoring recommended."
        elif posture == 'WARNING':
            if flow_index < 0.7:
                explanation += " Flow degradation observed, indicating operational stress."
            else:
                explanation += " Significant operational stress detected."
        elif posture == 'CRITICAL':
            if flow_index < 0.3:
                explanation += " Flow collapse detected, indicating severe operational failure."
            else:
                explanation += " Critical operational conditions detected."
        
        return explanation
    
    def _generate_single_explanation(self, row: pd.Series,
                                    baselines_df: pd.DataFrame) -> str:
        """
        Generate explanation for a single flagged region.
        
        Template format includes operational load context:
        - Load state (busy vs normal)
        - Wait state (elevated vs normal)
        - Flow continuity (healthy vs degrading)
        - Why congestion is or is not a problem
        """
        h3_cell = row.get('h3_cell', 'Unknown')
        risk_type = row.get('risk_type', 'unknown_risk')
        signal_details = row.get('signal_details', [])
        timestamp = row.get('timestamp', datetime.now())
        
        # Get operational load metrics (with defaults if not present)
        load_index = row.get('load_index', 1.0)
        if pd.isna(load_index):
            load_index = 1.0
        flow_index = row.get('flow_index', 1.0)
        if pd.isna(flow_index):
            flow_index = 1.0
        wait_pressure = row.get('wait_pressure', 0.0)
        if pd.isna(wait_pressure):
            wait_pressure = 0.0
        posture = row.get('posture', 'NORMAL')
        
        # Build operational context
        op_context = self._build_operational_context(float(load_index), float(flow_index), float(wait_pressure), str(posture))
        
        if not signal_details:
            return f"Region {h3_cell} flagged for {risk_type}. {op_context}"
        
        # Build signal descriptions
        signal_descriptions = []
        
        for detail in signal_details:
            signal = detail.get('signal', 'unknown')
            zscore = detail.get('zscore', 0.0)
            anomaly_level = detail.get('anomaly_level', 'unknown')
            
            # Format z-score
            abs_z = abs(zscore)
            z_str = f"{abs_z:.1f}σ"
            
            # Get signal description
            signal_desc = self._describe_signal(signal)
            
            # Get anomaly strength description
            if anomaly_level == 'strong':
                strength = "strong"
            elif anomaly_level == 'weak':
                strength = "moderate"
            else:
                strength = "mild"
            
            signal_descriptions.append(
                f"{signal_desc} ({z_str}, {strength} anomaly)"
            )
        
        # Combine signal descriptions
        if len(signal_descriptions) == 1:
            signal_text = signal_descriptions[0]
        elif len(signal_descriptions) == 2:
            signal_text = f"{signal_descriptions[0]} combined with {signal_descriptions[1]}"
        else:
            signal_text = ", ".join(signal_descriptions[:-1]) + f", and {signal_descriptions[-1]}"
        
        # Get baseline period
        baseline_period = "3-year seasonal"  # From config
        
        # Get risk type description
        risk_desc = self._describe_risk_type(risk_type)
        
        # Build explanation with conservative language
        # LEVEL-3: NO prediction claims - only current risk condition assessment
        # Format: What changed → Why it matters (NO future predictions)
        explanation = (
            f"Node {h3_cell} currently shows {signal_text}, "
            f"diverging from its {baseline_period} baseline. "
            f"The convergence of these anomalies indicates {risk_desc} conditions are present. "
        )
        
        # Add operational context
        explanation += f" {op_context}"
        
        # Add conservative closing
        explanation += (
            f" This pattern has been observed in historical disruption events, "
            f"but does not predict future occurrences."
        )
        
        return explanation
    
    def _describe_signal(self, signal: str) -> str:
        """Convert signal name to human-readable description."""
        signal_map = {
            'temp_anomaly': 'abnormal temperature deviation',
            'rain_anomaly': 'rainfall anomaly',
            'wind_anomaly': 'wind pattern anomaly',
            'shipping_volume': 'shipping slowdown',
            'port_activity': 'port activity disruption',
            'trade_flow': 'trade flow disruption',
            'activity_level': 'abnormal activity level',
            'sentiment_index': 'sentiment shift',
            'volatility_index': 'market volatility spike',
            'liquidity_metric': 'liquidity disruption'
        }
        
        return signal_map.get(signal, signal.replace('_', ' '))
    
    def _describe_risk_type(self, risk_type: str) -> str:
        """Convert risk type to human-readable description."""
        risk_map = {
            'infra_risk': 'infrastructure disruption',
            'unrest_risk': 'social unrest',
            'economic_risk': 'economic stress',
            'environmental_risk': 'environmental disruption',
            'logistics': 'logistics disruption',
            'social': 'social disruption',
            'financial': 'financial stress'
        }
        
        return risk_map.get(risk_type, risk_type.replace('_', ' '))
    
    def generate_decision_hints(self, explained_df: pd.DataFrame) -> pd.DataFrame:
        """
        Generate decision hints based on risk type and confidence.
        
        Returns DataFrame with decision_hint column added.
        """
        hints_df = explained_df.copy()
        
        decision_hints = []
        
        for _, row in hints_df.iterrows():
            if not row.get('risk_flag', False):
                decision_hints.append("")
                continue
            
            risk_type = row.get('risk_type', 'unknown')
            signal_count = row.get('anomalous_signal_count', 0)
            
            # Generate hint based on risk type with actionable guidance
            confidence = row.get('confidence', 'LOW')
            
            if risk_type == 'infra_risk':
                hint = "Action: Verify port/shipping status. Check weather forecasts. "
                hint += "Prepare logistics alternatives if confidence is HIGH."
            elif risk_type == 'unrest_risk':
                hint = "Action: Monitor social media activity levels. "
                hint += "Review financial market indicators. Increase local awareness."
            elif risk_type == 'economic_risk':
                hint = "Action: Review trade flow data. Check market volatility. "
                hint += "Assess supply chain exposure."
            elif risk_type == 'environmental_risk':
                hint = "Action: Verify weather conditions. Check resource availability. "
                hint += "Monitor for cascading infrastructure impacts."
            else:
                hint = "Action: Monitor situation closely. Gather additional intelligence. "
                hint += "Review all available signals."
            
            # Add confidence and signal context
            if confidence == 'HIGH':
                hint += " HIGH confidence: Multiple strong signals detected."
            elif signal_count >= 4:
                hint += " Multiple converging signals indicate elevated risk."
            elif signal_count >= 2:
                hint += " Multiple signals detected."
            
            decision_hints.append(hint)
        
        hints_df['decision_hint'] = decision_hints
        
        return hints_df


if __name__ == "__main__":
    # Example usage
    engine = ExplanationEngine()
    
    # Create sample data
    fused_df = pd.DataFrame({
        'h3_cell': ['a'],
        'timestamp': [datetime(2024, 1, 15)],
        'risk_flag': [True],
        'risk_type': ['infra_risk'],
        'anomalous_signals': [['temp_anomaly', 'shipping_volume']],
        'signal_details': [[
            {'signal': 'temp_anomaly', 'zscore': 2.8, 'anomaly_level': 'strong'},
            {'signal': 'shipping_volume', 'zscore': 2.2, 'anomaly_level': 'strong'}
        ]]
    })
    
    anomaly_scores = pd.DataFrame({
        'h3_cell': ['a'],
        'timestamp': [datetime(2024, 1, 15)]
    })
    
    baselines = pd.DataFrame({
        'h3_cell': ['a'],
        'metric': ['temp_anomaly']
    })
    
    explained = engine.generate_explanations(fused_df, anomaly_scores, baselines)
    print("Explanations:")
    print(explained[['h3_cell', 'risk_type', 'explanation']])
    
    with_hints = engine.generate_decision_hints(explained)
    print("\nWith decision hints:")
    print(with_hints[['h3_cell', 'explanation', 'decision_hint']])

