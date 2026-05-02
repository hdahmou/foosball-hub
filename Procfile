release: python -m scripts.bootstrap_database
web: uvicorn app.main:app --host=0.0.0.0 --port=${PORT:-5000}
