# What Makes an Open-Source Project Popular? Stars, Languages and Activity on GitHub
SENG425 Data Science – Final Project – Ceyda Erginyürek (22050911001)

## Files
- `collect_data.py` – data collection from the GitHub REST API and the Stack Exchange API
- `SENG425_GitHub_Popularity.ipynb` – full analysis: cleaning, EDA, TF-IDF, K-Means, models, evaluation
- `data/repos_raw.csv`, `data/readmes.jsonl`, `data/so_language_counts.csv` – raw collected data (25 Dec 2026)
- `data/repos_clean.csv` – cleaned dataset with engineered features
- `data/model_results.csv`, `data/ablation_results.csv` – model results
- `figures/` – all figures used in the report, poster and slides

## How to run
1. `pip install requests pandas numpy scipy scikit-learn matplotlib jupyter`
2. (optional, to collect fresh data) set `GITHUB_TOKEN` and run `python collect_data.py`
3. Open and run `SENG425_GitHub_Popularity.ipynb`
