# Towards LLM-Enhanced Android Taint Analysis

## Overview

This repository contains research and evaluation code for enhancing Android taint analysis using Large Language Models (LLMs). The project explores how LLMs can improve the detection and tracking of sensitive data flows in Android applications.

## Repository Structure

### `Baseline_Analysis_Result/`
Contains baseline taint analysis results and evaluation scripts:
- **scripts/**: Utility scripts for metrics calculation, ground truth validation, and result generation
- **Results/**: Organized baseline analysis results
  - `generated/`: Raw results including merged and parsed output
  - `corrected/`: Validated results compared against ground truth
    - `results_flowdroid_vs_ground_truth.csv`
    - `results_gemini-3-flash-preview_vs_ground_truth.csv`
    - `results_qwen3_5_27b_vs_ground_truth.csv`

### `RealWorld_Results/`
Analysis results on real-world Android applications:
- **merged/**: Consolidated results from LLM analysis
  - `Gemini-3_Flash/`: Aggregated results from Gemini-3-Flash model
- **raw_data/**: Raw analysis output from different LLM models
  - `results_gemini-3-flash-preview/`: Individual APK analysis results
  - `results_qwen3.5_27b/`: Individual APK analysis results from Qwen model

### `src/`
Main evaluation framework with specialized evaluation modules:

#### `Baseline_MCP_Eval/`
Evaluation of LLM-enhanced taint analysis on benchmark dataset.

#### `RealWorld_MCP_Eval/`
Evaluation on real-world Android applications:
- **code/**: APK analysis and processing utilities
- **results_gemini-3-flash-preview/**: Results from Gemini model on real-world APKs
- **results_qwen3.5_27b/**: Results from Qwen model on real-world APKs

### `MCP_Configuration/`
Model Context Protocol configuration and documentation:
- Setup and configuration guidelines for the MCP framework


## Evaluation Framework

### Tested LLM Models
- Gemini-3-Flash-Preview
- Qwen-3.5-27B




## Output and Results

### Baseline Results Structure
```
Baseline_Analysis_Result/Results/
  ├── generated/
  │   ├── merged_results/        # Combined results from multiple runs
  │   └── parsed_results/        # Processed and structured results
  └── corrected/
      ├── results_flowdroid_vs_ground_truth.csv
      ├── results_gemini-3-flash-preview_vs_ground_truth.csv
      └── results_qwen3_5_27b_vs_ground_truth.csv
```

### Evaluation Results Structure
```
src/[Baseline|RealWorld]_MCP_Eval/
  ├── code/                      # Analysis utilities and test cases
  ├── results_gemini-3-flash-preview/
  │   └── [Category]/
  │       ├── [Test_Case_1].json
  │       ├── [Test_Case_2].json
  │       └── ...
  └── results_qwen3.5_27b/
      └── [Category]/
          ├── [Test_Case_1].json
          ├── [Test_Case_2].json
          └── ...
```

Each result file contains detected source-sink pairs and associated metadata from the LLM analysis.
