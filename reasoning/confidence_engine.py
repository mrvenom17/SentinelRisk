"""
Confidence Engine Module

Purpose: Compute confidence levels for risk flags.
Output: LOW / MEDIUM / HIGH - decision-friendly, not probabilities.
"""

import pandas as pd
import numpy as np
from typing import Dict, List, Optional
import yaml


class ConfidenceEngine:
    """
    Computes confidence levels for risk flags.
    Confidence is based on:
    - Number of signals
    - Strength of anomalies
    - Presence of regime shift
    """
    
    def __init__(self, config_path: str = "config/settings.yaml"):
        """Initialize with confidence configuration."""
        with open(config_path, 'r') as f:
            self.config = yaml.safe_load(f)
        
        confidence_config = self.config.get('confidence', {})
        self.low_threshold = confidence_config.get('low_threshold', 2)
        self.medium_threshold = confidence_config.get('medium_threshold', 3)
        self.high_threshold = confidence_config.get('high_threshold', 4)
        self.strong_anomaly_bonus = confidence_config.get('strong_anomaly_bonus', True)
        
        self.thresholds = self.config['anomaly_thresholds']['zscore']
    
    def compute_confidence(self, fused_df: pd.DataFrame,
                          anomaly_scores_df: Optional[pd.DataFrame] = None,
                          regime_shift_df: Optional[pd.DataFrame] = None,
                          h3_col: str = 'h3_cell',
                          timestamp_col: str = 'timestamp') -> pd.DataFrame:
        """
        Compute confidence levels for risk flags.
        
        Args:
            fused_df: DataFrame from signal_fusion.py
            anomaly_scores_df: Optional DataFrame from anomaly_scores.py
            regime_shift_df: Optional DataFrame from regime_shift.py
            h3_col: Name of H3 cell column
            timestamp_col: Name of timestamp column
        
        Returns:
            DataFrame with confidence level added
        """
        confidence_df = fused_df.copy()
        
        # Merge with anomaly scores if provided
        if anomaly_scores_df is not None:
            confidence_df = pd.merge(
                confidence_df,
                anomaly_scores_df,
                on=[h3_col, timestamp_col],
                how='left',
                suffixes=('', '_score')
            )
        
        # Merge with regime shift if provided
        if regime_shift_df is not None:
            confidence_df = pd.merge(
                confidence_df,
                regime_shift_df,
                on=[h3_col, timestamp_col],
                how='left',
                suffixes=('', '_regime')
            )
        
        confidence_levels = []
        confidence_scores = []
        
        for _, row in confidence_df.iterrows():
            if not row.get('risk_flag', False):
                confidence_levels.append('NONE')
                confidence_scores.append(0)
                continue
            
            score = self._compute_confidence_score(row)
            level = self._score_to_level(score)
            
            confidence_scores.append(score)
            confidence_levels.append(level)
        
        confidence_df['confidence_score'] = confidence_scores
        confidence_df['confidence'] = confidence_levels
        
        return confidence_df
    
    def _compute_confidence_score(self, row: pd.Series) -> int:
        """
        Compute numeric confidence score.
        
        Factors:
        - Number of anomalous signals (base score)
        - Strength of anomalies (bonus)
        - Regime shift presence (bonus)
        """
        score = 0
        
        # Base score: number of signals
        signal_count = row.get('anomalous_signal_count', 0)
        score += signal_count
        
        # Bonus for strong anomalies
        if self.strong_anomaly_bonus:
            signal_details = row.get('signal_details', [])
            strong_count = sum(1 for detail in signal_details 
                             if detail.get('anomaly_level') == 'strong')
            score += strong_count
        
        # Bonus for regime shift
        if row.get('regime_shift', False):
            score += 2
        
        return score
    
    def _score_to_level(self, score: int) -> str:
        """
        Convert numeric score to confidence level.
        
        Returns: 'LOW', 'MEDIUM', or 'HIGH'
        """
        if score >= self.high_threshold:
            return 'HIGH'
        elif score >= self.medium_threshold:
            return 'MEDIUM'
        elif score >= self.low_threshold:
            return 'LOW'
        else:
            return 'LOW'
    
    def get_high_confidence_flags(self, confidence_df: pd.DataFrame) -> pd.DataFrame:
        """Get only high confidence risk flags."""
        return confidence_df[
            (confidence_df['risk_flag'] == True) &
            (confidence_df['confidence'] == 'HIGH')
        ].copy()
    
    def get_confidence_summary(self, confidence_df: pd.DataFrame) -> pd.DataFrame:
        """Generate summary statistics by confidence level."""
        flagged = confidence_df[confidence_df['risk_flag'] == True].copy()
        
        if len(flagged) == 0:
            return pd.DataFrame()
        
        summary = flagged.groupby('confidence').agg({
            'h3_cell': 'nunique',
            'confidence_score': ['mean', 'min', 'max']
        }).reset_index()
        
        summary.columns = ['confidence', 'unique_regions', 'avg_score', 'min_score', 'max_score']
        
        return summary.sort_values('unique_regions', ascending=False)


if __name__ == "__main__":
    # Example usage
    engine = ConfidenceEngine()
    
    # Create sample data
    fused_df = pd.DataFrame({
        'h3_cell': ['a', 'b', 'c'],
        'timestamp': pd.date_range('2024-01-01', periods=3, freq='6H'),
        'risk_flag': [True, True, False],
        'anomalous_signal_count': [4, 2, 0],
        'signal_details': [
            [
                {'signal': 'temp_anomaly', 'zscore': 2.8, 'anomaly_level': 'strong'},
                {'signal': 'rain_anomaly', 'zscore': 2.5, 'anomaly_level': 'strong'},
                {'signal': 'shipping_volume', 'zscore': 2.2, 'anomaly_level': 'strong'},
                {'signal': 'port_activity', 'zscore': 1.8, 'anomaly_level': 'weak'}
            ],
            [
                {'signal': 'temp_anomaly', 'zscore': 1.6, 'anomaly_level': 'weak'},
                {'signal': 'rain_anomaly', 'zscore': 1.5, 'anomaly_level': 'weak'}
            ],
            []
        ]
    })
    
    confidence_df = engine.compute_confidence(fused_df)
    print("Confidence levels:")
    print(confidence_df[['h3_cell', 'risk_flag', 'confidence', 'confidence_score']])
    
    high_conf = engine.get_high_confidence_flags(confidence_df)
    print(f"\nHigh confidence flags: {len(high_conf)}")
    
    summary = engine.get_confidence_summary(confidence_df)
    print("\nConfidence summary:")
    print(summary)

