"""
Decision Evaluator - Level-4 Requirement

Purpose: Evaluate decisions (postures), not models.

Validates operational intelligence decisions against ground truth.
"""

from typing import Dict, List, Optional
import pandas as pd
import numpy as np
from datetime import datetime
import logging

logger = logging.getLogger(__name__)


class DecisionEvaluator:
    """
    Evaluates operational intelligence decisions.
    
    Validates postures and disruption flags against ground truth,
    not model predictions.
    """
    
    def __init__(self):
        """Initialize decision evaluator."""
        pass
    
    def evaluate_decision(self, predicted: Dict, actual: Dict) -> Dict:
        """
        Evaluate a single decision against ground truth.
        
        Args:
            predicted: Dict with 'posture', 'disruption', etc.
            actual: Dict with ground truth 'posture', 'disruption', etc.
        
        Returns:
            Evaluation dict with tp, fp, fn, tn flags
        """
        # Extract postures
        pred_posture = predicted.get('posture', 'NORMAL')
        actual_posture = actual.get('posture', 'NORMAL')
        
        # Extract disruption flags
        pred_disruption = predicted.get('disruption', False)
        actual_disruption = actual.get('disruption', False)
        
        # Compute confusion matrix for disruption detection
        tp = int(pred_disruption and actual_disruption)
        fp = int(pred_disruption and not actual_disruption)
        fn = int(not pred_disruption and actual_disruption)
        tn = int(not pred_disruption and not actual_disruption)
        
        # Compute posture accuracy
        posture_correct = int(pred_posture == actual_posture)
        
        return {
            "tp": tp,
            "fp": fp,
            "fn": fn,
            "tn": tn,
            "posture_correct": posture_correct,
            "predicted_posture": pred_posture,
            "actual_posture": actual_posture
        }
    
    def evaluate_batch(self, predicted_list: List[Dict], actual_list: List[Dict]) -> Dict:
        """
        Evaluate a batch of decisions.
        
        Args:
            predicted_list: List of predicted decision dicts
            actual_list: List of actual/ground truth decision dicts
        
        Returns:
            Aggregated evaluation metrics
        """
        if len(predicted_list) != len(actual_list):
            raise ValueError("Predicted and actual lists must have same length")
        
        results = []
        for pred, actual in zip(predicted_list, actual_list):
            result = self.evaluate_decision(pred, actual)
            results.append(result)
        
        # Aggregate metrics
        total_tp = sum(r['tp'] for r in results)
        total_fp = sum(r['fp'] for r in results)
        total_fn = sum(r['fn'] for r in results)
        total_tn = sum(r['tn'] for r in results)
        
        # Compute metrics
        precision = total_tp / (total_tp + total_fp) if (total_tp + total_fp) > 0 else 0.0
        recall = total_tp / (total_tp + total_fn) if (total_tp + total_fn) > 0 else 0.0
        f1_score = 2 * (precision * recall) / (precision + recall) if (precision + recall) > 0 else 0.0
        accuracy = (total_tp + total_tn) / len(results) if len(results) > 0 else 0.0
        
        posture_accuracy = sum(r['posture_correct'] for r in results) / len(results) if len(results) > 0 else 0.0
        
        return {
            "total_decisions": len(results),
            "tp": total_tp,
            "fp": total_fp,
            "fn": total_fn,
            "tn": total_tn,
            "precision": precision,
            "recall": recall,
            "f1_score": f1_score,
            "accuracy": accuracy,
            "posture_accuracy": posture_accuracy
        }
    
    def evaluate_from_dataframes(self, predicted_df: pd.DataFrame, actual_df: pd.DataFrame,
                                merge_keys: List[str] = ['port_id', 'timestamp']) -> Dict:
        """
        Evaluate decisions from DataFrames.
        
        Args:
            predicted_df: DataFrame with predicted decisions
            actual_df: DataFrame with ground truth
            merge_keys: Columns to merge on
        
        Returns:
            Aggregated evaluation metrics
        """
        # Merge predicted and actual
        merged = pd.merge(
            predicted_df,
            actual_df,
            on=merge_keys,
            how='inner',
            suffixes=('_pred', '_actual')
        )
        
        if merged.empty:
            logger.warning("No matching records found for evaluation")
            return {
                "total_decisions": 0,
                "tp": 0, "fp": 0, "fn": 0, "tn": 0,
                "precision": 0.0, "recall": 0.0, "f1_score": 0.0,
                "accuracy": 0.0, "posture_accuracy": 0.0
            }
        
        # Extract decisions
        predicted_list = []
        actual_list = []
        
        for _, row in merged.iterrows():
            pred = {
                'posture': row.get('posture_pred', 'NORMAL'),
                'disruption': row.get('disruption_pred', False)
            }
            actual = {
                'posture': row.get('posture_actual', 'NORMAL'),
                'disruption': row.get('disruption_actual', False)
            }
            predicted_list.append(pred)
            actual_list.append(actual)
        
        return self.evaluate_batch(predicted_list, actual_list)
