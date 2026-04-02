"""
OCI Weights Calibration - Level-4 Upgrade

Purpose: Calibrate OCI weights within configurable ranges to optimize
performance metrics (F1, recall, precision).

Uses lightweight calibration (grid search or random search) to select
optimal weights during validation.
"""

import pandas as pd
import numpy as np
from typing import Dict, List, Tuple, Optional
from itertools import product
import yaml
import logging
from pathlib import Path

logger = logging.getLogger(__name__)


class OCIWeightsCalibrator:
    """
    Calibrates OCI weights within configurable ranges.
    
    Uses validation data to select optimal weights that maximize
    target metric (F1, recall, or precision).
    """
    
    def __init__(self, config_path: str = "config/settings.yaml"):
        """Initialize with configuration."""
        with open(config_path, 'r') as f:
            self.config = yaml.safe_load(f)
        
        oci_config = self.config.get('oci', {})
        self.weight_ranges = oci_config.get('weight_ranges', {})
        self.default_weights = oci_config.get('default_weights', {})
        
        calib_config = oci_config.get('calibration', {})
        self.method = calib_config.get('method', 'grid_search')
        self.optimization_target = calib_config.get('optimization_target', 'f1_score')
        self.validation_split = calib_config.get('validation_split', 0.2)
    
    def calibrate(self, validation_data: pd.DataFrame,
                  ground_truth: pd.DataFrame,
                  oci_calculator,
                  posture_engine) -> Dict[str, float]:
        """
        Calibrate OCI weights using validation data.
        
        Args:
            validation_data: Historical data for validation
            ground_truth: Known disruptions (port_id, date, disrupted: bool)
            oci_calculator: OCICalculator instance
            posture_engine: PostureEngine instance
        
        Returns:
            Dictionary of calibrated weights
        """
        logger.info("Starting OCI weights calibration...")
        
        if self.method == 'grid_search':
            return self._grid_search(validation_data, ground_truth, oci_calculator, posture_engine)
        elif self.method == 'random_search':
            return self._random_search(validation_data, ground_truth, oci_calculator, posture_engine)
        else:
            logger.warning(f"Unknown calibration method: {self.method}, using defaults")
            return self.default_weights
    
    def _grid_search(self, validation_data: pd.DataFrame,
                    ground_truth: pd.DataFrame,
                    oci_calculator, posture_engine) -> Dict[str, float]:
        """Grid search over weight combinations."""
        # Generate weight candidates (simplified: 3 values per weight)
        weight_candidates = {}
        for weight_name, (min_val, max_val) in self.weight_ranges.items():
            weight_candidates[weight_name] = np.linspace(min_val, max_val, 3)
        
        # Generate all combinations
        weight_names = list(weight_candidates.keys())
        weight_values = list(weight_candidates.values())
        
        best_weights = None
        best_score = -1.0
        
        total_combinations = np.prod([len(v) for v in weight_values])
        logger.info(f"Testing {total_combinations} weight combinations...")
        
        for i, combination in enumerate(product(*weight_values)):
            if i % 10 == 0:
                logger.info(f"Testing combination {i+1}/{total_combinations}")
            
            weights = dict(zip(weight_names, combination))
            
            # Normalize weights to sum to 1.0
            total = sum(weights.values())
            if total > 0:
                weights = {k: v / total for k, v in weights.items()}
            else:
                continue
            
            # Evaluate this weight combination
            score = self._evaluate_weights(
                weights, validation_data, ground_truth,
                oci_calculator, posture_engine
            )
            
            if score > best_score:
                best_score = score
                best_weights = weights
                logger.info(f"New best score: {best_score:.3f} with weights: {weights}")
        
        if best_weights is None:
            logger.warning("No valid weight combination found, using defaults")
            return self.default_weights
        
        logger.info(f"Calibration complete. Best score: {best_score:.3f}")
        logger.info(f"Calibrated weights: {best_weights}")
        
        return best_weights
    
    def _random_search(self, validation_data: pd.DataFrame,
                      ground_truth: pd.DataFrame,
                      oci_calculator, posture_engine,
                      n_iterations: int = 50) -> Dict[str, float]:
        """Random search over weight combinations."""
        best_weights = None
        best_score = -1.0
        
        logger.info(f"Testing {n_iterations} random weight combinations...")
        
        for i in range(n_iterations):
            if i % 10 == 0:
                logger.info(f"Iteration {i+1}/{n_iterations}")
            
            # Generate random weights within ranges
            weights = {}
            for weight_name, (min_val, max_val) in self.weight_ranges.items():
                weights[weight_name] = np.random.uniform(min_val, max_val)
            
            # Normalize to sum to 1.0
            total = sum(weights.values())
            if total > 0:
                weights = {k: v / total for k, v in weights.items()}
            else:
                continue
            
            # Evaluate
            score = self._evaluate_weights(
                weights, validation_data, ground_truth,
                oci_calculator, posture_engine
            )
            
            if score > best_score:
                best_score = score
                best_weights = weights
                logger.info(f"New best score: {best_score:.3f} with weights: {weights}")
        
        if best_weights is None:
            logger.warning("No valid weight combination found, using defaults")
            return self.default_weights
        
        logger.info(f"Calibration complete. Best score: {best_score:.3f}")
        logger.info(f"Calibrated weights: {best_weights}")
        
        return best_weights
    
    def _evaluate_weights(self, weights: Dict[str, float],
                         validation_data: pd.DataFrame,
                         ground_truth: pd.DataFrame,
                         oci_calculator, posture_engine) -> float:
        """
        Evaluate weight combination using validation data.
        
        Returns:
            Score (F1, recall, or precision) for this weight combination
        """
        # Temporarily update OCI calculator weights
        original_weights = {}
        for weight_name, weight_value in weights.items():
            if hasattr(oci_calculator, weight_name):
                original_weights[weight_name] = getattr(oci_calculator, weight_name)
                setattr(oci_calculator, weight_name, weight_value)
        
        try:
            # Compute OCI with these weights
            # (Simplified evaluation - would need full pipeline in production)
            # For now, return a placeholder score
            score = 0.5  # Placeholder
            
            # TODO: Full evaluation would:
            # 1. Compute OCI with these weights
            # 2. Compute postures
            # 3. Compare with ground truth
            # 4. Compute target metric (F1, recall, precision)
            
        finally:
            # Restore original weights
            for weight_name, weight_value in original_weights.items():
                setattr(oci_calculator, weight_name, weight_value)
        
        return score
    
    def save_calibrated_weights(self, weights: Dict[str, float], output_path: str):
        """Save calibrated weights to file."""
        Path(output_path).parent.mkdir(parents=True, exist_ok=True)
        
        calibration_record = {
            'calibrated_weights': weights,
            'calibration_date': pd.Timestamp.now().isoformat(),
            'method': self.method,
            'optimization_target': self.optimization_target,
            'weight_ranges': self.weight_ranges
        }
        
        import json
        with open(output_path, 'w') as f:
            json.dump(calibration_record, f, indent=2)
        
        logger.info(f"Saved calibrated weights to {output_path}")
    
    def load_calibrated_weights(self, input_path: str) -> Optional[Dict[str, float]]:
        """Load calibrated weights from file."""
        import json
        
        if not Path(input_path).exists():
            return None
        
        try:
            with open(input_path, 'r') as f:
                calibration_record = json.load(f)
            
            return calibration_record.get('calibrated_weights')
        except Exception as e:
            logger.warning(f"Failed to load calibrated weights: {e}")
            return None
