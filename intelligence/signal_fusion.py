"""
Signal Fusion Module

Purpose: Combine anomaly flags and regime shift to determine risk type.
Mapping is explicit and rule-based - no learned weights.
"""

import pandas as pd
import numpy as np
from typing import Dict, List, Optional
import yaml


class SignalFusion:
    """
    Fuses multiple signals to determine risk type.
    Uses explicit rule-based mapping from config.
    """
    
    def __init__(self, config_path: str = "config/settings.yaml"):
        """Initialize with risk type mapping from config."""
        with open(config_path, 'r') as f:
            self.config = yaml.safe_load(f)
        
        self.risk_type_mapping = self.config.get('risk_type_mapping', {})
        self.signal_categories = self.config.get('signal_categories', {})
    
    def fuse_signals(self, risk_flags_df: pd.DataFrame,
                    regime_shift_df: Optional[pd.DataFrame] = None,
                    h3_col: str = 'h3_cell',
                    timestamp_col: str = 'timestamp') -> pd.DataFrame:
        """
        OPTIMIZED: Fuses signals using vectorized logic and composite keys.
        Prevents row-count explosion and OOM errors.
        """
        if risk_flags_df.empty:
            return risk_flags_df

        # 1. DEDUPLICATE: Ensure we have one record per cell/timestamp before merging
        # This prevents the "Join Explosion" (1:many becomes many:many)
        risk_flags = risk_flags_df.groupby([h3_col, timestamp_col]).first().reset_index()

        if regime_shift_df is not None:
            regime_shift = regime_shift_df.groupby([h3_col, timestamp_col]).first().reset_index()
            fused = pd.merge(
                risk_flags,
                regime_shift,
                on=[h3_col, timestamp_col],
                how='left',
                suffixes=('', '_regime')
            )
        else:
            fused = risk_flags.copy()

        # 2. VECTORIZED CATEGORY MAPPING
        # Instead of iterrows(), we create a flattened string of anomalous signals
        fused['signal_str'] = fused['anomalous_signals'].astype(str)
        fused['risk_type'] = 'none'
        
        # Define masks for high-speed filtering
        s_str = fused['signal_str']
        is_weather = s_str.str.contains('temp|rain|wind', case=False)
        is_trade = s_str.str.contains('shipping|port|trade', case=False)
        is_social = s_str.str.contains('activity|sentiment', case=False)
        is_finance = s_str.str.contains('volatility|liquidity', case=False)
        
        # 3. APPLY RULES (LOCKED USE-CASE: Infrastructure Failure)
        # We use .loc with boolean masks for O(1) assignment speed
        mask_flag = (fused['risk_flag'] == True)
        
        # Broad categories
        fused.loc[mask_flag & is_weather, 'risk_type'] = 'environmental_risk'
        fused.loc[mask_flag & is_trade, 'risk_type'] = 'logistics_risk'
        fused.loc[mask_flag & is_social, 'risk_type'] = 'social_risk'
        fused.loc[mask_flag & is_finance, 'risk_type'] = 'financial_risk'
        
        # Convergent categories (Highest Priority)
        fused.loc[mask_flag & is_trade & is_finance, 'risk_type'] = 'economic_risk'
        fused.loc[mask_flag & is_social & is_finance, 'risk_type'] = 'unrest_risk'
        fused.loc[mask_flag & is_weather & is_trade, 'risk_type'] = 'infra_risk'

        return fused.drop(columns=['signal_str'])
    
    def _map_signals_to_categories(self, signals: List[str]) -> List[str]:
        """
        Map signal names to their categories.
        
        Returns list of category names.
        """
        categories = []
        
        for category, category_signals in self.signal_categories.items():
            if any(signal in category_signals for signal in signals):
                categories.append(category)
        
        return list(set(categories))
    
    def _determine_risk_type(self, signal_categories: List[str],
                            row: pd.Series) -> str:
        """
        Determine risk type based on signal categories and mapping rules.
        
        Returns risk type string.
        """
        # Check each risk type mapping
        for risk_type, required_categories in self.risk_type_mapping.items():
            if all(cat in signal_categories for cat in required_categories):
                return risk_type
        
        # Default based on categories present
        if 'weather' in signal_categories and 'trade' in signal_categories:
            return 'infra_risk'
        elif 'social' in signal_categories and 'finance' in signal_categories:
            return 'unrest_risk'
        elif 'trade' in signal_categories and 'finance' in signal_categories:
            return 'economic_risk'
        elif 'weather' in signal_categories:
            return 'environmental_risk'
        elif len(signal_categories) > 0:
            return f"{signal_categories[0]}_risk"
        else:
            return 'unknown_risk'
    
    def get_risk_summary(self, fused_df: pd.DataFrame) -> pd.DataFrame:
        """
        Generate summary statistics by risk type.
        
        Returns DataFrame with counts and statistics per risk type.
        """
        flagged = fused_df[fused_df['risk_flag'] == True].copy()
        
        if len(flagged) == 0:
            return pd.DataFrame()
        
        summary = flagged.groupby('risk_type').agg({
            'h3_cell': 'nunique',
            'anomalous_signal_count': ['mean', 'min', 'max']
        }).reset_index()
        
        summary.columns = ['risk_type', 'unique_regions', 'avg_signals', 'min_signals', 'max_signals']
        
        return summary.sort_values('unique_regions', ascending=False)


if __name__ == "__main__":
    # Example usage
    fusion = SignalFusion()
    
    # Create sample risk flags
    risk_flags = pd.DataFrame({
        'h3_cell': ['a', 'b', 'c'],
        'timestamp': pd.date_range('2024-01-01', periods=3, freq='6H'),
        'risk_flag': [True, True, False],
        'anomalous_signals': [
            ['temp_anomaly', 'shipping_volume'],
            ['activity_level', 'volatility_index'],
            []
        ],
        'anomalous_signal_count': [2, 2, 0]
    })
    
    fused = fusion.fuse_signals(risk_flags)
    print("Fused signals:")
    print(fused[['h3_cell', 'risk_flag', 'risk_type', 'anomalous_signals']])
    
    summary = fusion.get_risk_summary(fused)
    print("\nRisk summary:")
    print(summary)

