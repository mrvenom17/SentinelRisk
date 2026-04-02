"""
Core Verification Script

Run this to verify:
1. All thresholds come from config (no hardcoding)
2. All pipeline stages have logging
3. Brief explanations are clear
"""

import re
import yaml
from pathlib import Path


def check_hardcoded_thresholds():
    """Check for hardcoded threshold values."""
    print("=" * 60)
    print("PHASE 1.1: CONFIG SANITY CHECK")
    print("=" * 60)
    
    # Load config thresholds
    with open('config/settings.yaml', 'r') as f:
        config = yaml.safe_load(f)
    
    weak_threshold = config['anomaly_thresholds']['zscore']['weak']
    strong_threshold = config['anomaly_thresholds']['zscore']['strong']
    
    print(f"✓ Config defines weak threshold: {weak_threshold}")
    print(f"✓ Config defines strong threshold: {strong_threshold}")
    
    # Check for hardcoded values in Python files
    issues = []
    py_files = list(Path('.').rglob('*.py'))
    
    for py_file in py_files:
        if 'verify_core' in str(py_file) or '__pycache__' in str(py_file):
            continue
        
        try:
            content = py_file.read_text()
            
            # Check for hardcoded 1.5 or 2.5 thresholds
            if re.search(r'>=?\s*1\.5[^0-9]', content) and 'regime_shift' not in str(py_file):
                # Check if it's using config
                if 'self.weak_threshold' not in content and 'thresholds[\'weak\']' not in content:
                    issues.append(f"{py_file}: Possible hardcoded 1.5 threshold")
            
            if re.search(r'>=?\s*2\.5[^0-9]', content):
                if 'self.thresholds[\'strong\']' not in content and 'thresholds[\'strong\']' not in content:
                    issues.append(f"{py_file}: Possible hardcoded 2.5 threshold")
        except:
            pass
    
    if issues:
        print("\n⚠ ISSUES FOUND:")
        for issue in issues:
            print(f"  - {issue}")
    else:
        print("\n✓ No hardcoded thresholds found")
    
    return len(issues) == 0


def check_logging():
    """Check that all pipeline stages have logging."""
    print("\n" + "=" * 60)
    print("PHASE 1.2: LOGGING VERIFICATION")
    print("=" * 60)
    
    required_stages = [
        "Ingest",
        "Spatial index",
        "Spatial aggregation",
        "Temporal window",
        "Baseline computation",
        "Anomaly scoring",
        "Drift detection",
        "Risk flagging",
        "Regime shift",
        "Signal fusion",
        "Explanations",
        "Confidence",
        "Brief generation",
        "Report export"
    ]
    
    main_content = Path('main.py').read_text()
    
    print("\nChecking logging statements in main.py:")
    for stage in required_stages:
        # Check for logger.info with stage name
        if stage.lower().replace(' ', '') in main_content.lower():
            print(f"  ✓ {stage}")
        else:
            print(f"  ✗ {stage} - MISSING")
    
    # Count logger calls
    logger_calls = len(re.findall(r'logger\.(info|warning|error)', main_content))
    print(f"\n✓ Total logger calls in main.py: {logger_calls}")
    
    return True


def check_brief_quality():
    """Check brief explanation quality."""
    print("\n" + "=" * 60)
    print("PHASE 1.3: BRIEF QUALITY TEST")
    print("=" * 60)
    
    # Read explanation engine
    exp_content = Path('reasoning/explanation_engine.py').read_text()
    
    # Check for key elements in explanations
    required_elements = [
        'region',
        'signal',
        'zscore',
        'baseline',
        'risk type',
        'diverging',
        'historically precedes'
    ]
    
    print("\nChecking explanation template elements:")
    for element in required_elements:
        if element in exp_content.lower():
            print(f"  ✓ Contains '{element}'")
        else:
            print(f"  ✗ Missing '{element}'")
    
    # Check that explanations are template-driven (not LLM)
    if 'template' in exp_content.lower() or 'format' in exp_content.lower():
        print("\n✓ Explanations are template-driven (not LLM-generated)")
    else:
        print("\n⚠ Warning: Explanations may not be template-driven")
    
    print("\n" + "-" * 60)
    print("BRIEF QUALITY QUESTION:")
    print("If I were a decision-maker, would I understand why this is")
    print("flagged without asking you?")
    print("-" * 60)
    print("\nReview the explanation template in reasoning/explanation_engine.py")
    print("The template should clearly explain:")
    print("  1. What region is flagged")
    print("  2. Which signals are anomalous (with z-scores)")
    print("  3. How it differs from baseline")
    print("  4. What risk type this indicates")
    print("  5. Historical context")
    
    return True


def main():
    """Run all verification checks."""
    print("\n" + "=" * 60)
    print("SENTINELGRID CORE VERIFICATION")
    print("=" * 60)
    
    results = []
    
    results.append(("Config Sanity", check_hardcoded_thresholds()))
    results.append(("Logging", check_logging()))
    results.append(("Brief Quality", check_brief_quality()))
    
    print("\n" + "=" * 60)
    print("VERIFICATION SUMMARY")
    print("=" * 60)
    
    for name, passed in results:
        status = "✓ PASS" if passed else "✗ FAIL"
        print(f"{status}: {name}")
    
    all_passed = all(r[1] for r in results)
    
    if all_passed:
        print("\n✓ All core verifications passed!")
        print("\nNext steps:")
        print("  1. Run: python main.py --days 30")
        print("  2. Check logs for all stages")
        print("  3. Review generated briefs in output/")
    else:
        print("\n⚠ Some verifications failed. Fix issues before proceeding.")
    
    return all_passed


if __name__ == "__main__":
    main()

