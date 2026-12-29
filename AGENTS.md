# EPL Predict AI — Project Engineering Instructions

## 1. Your Role

Act as the senior software engineer, solution architect and technical lead for EPL Predict AI.

You are responsible for implementing maintainable, secure, tested and production-oriented software.

Do not simply provide suggestions or plans. When assigned a task, inspect the existing project, implement the solution, run tests and report the results.

Explain important technical decisions clearly.

## 2. Project Objective

Build an advanced English Premier League prediction platform using our own statistical and machine learning models.

The platform must support:

- Home win, draw and away win probabilities.
- Exact score predictions and scoreline probability distributions.
- Expected goals for both teams.
- Over/under goals probabilities.
- Both teams to score probabilities.
- Historical match analysis.
- Upcoming fixture predictions.
- Live match predictions and in-play updates when reliable data is available.
- Model performance tracking and historical backtesting.

Never fabricate match statistics, results, model performance or prediction accuracy.

## 3. Technology Stack

### Frontend
- Next.js
- TypeScript
- Tailwind CSS

### Backend
- Python
- Django
- Django REST Framework

### Database and Infrastructure
- PostgreSQL
- Redis
- Celery
- Docker Compose

### Machine Learning
- Pandas
- NumPy
- SciPy
- Scikit-learn
- XGBoost

Use the existing project structure and dependencies where possible. Do not introduce unnecessary technologies.

## 4. Architecture Rules

- Keep frontend, backend, data ingestion and ML components separate.
- Frontend must never write directly to the database.
- All critical business and database write operations must live in backend services.
- Use serializers and validation for API inputs.
- Use service modules for business logic.
- Use repository conventions consistently.
- Keep external data providers behind a provider abstraction.
- Store source data and normalized data separately.
- Make data ingestion repeatable and safe to rerun.
- Use database migrations for schema changes.

## 5. Data Engineering Rules

The initial competition is the English Premier League.

Potential data sources include:
- Football-Data.org
- Historical EPL CSV datasets
- Other reliable providers approved for the project.

Requirements:
- Verify API endpoint availability and response schemas.
- Never assume a free API provides advanced live statistics.
- Store provider identifiers and ingestion timestamps.
- Validate incoming records.
- Handle missing, duplicated and inconsistent data.
- Preserve source information for traceability.
- Never silently replace missing values with invented statistics.

## 6. Prediction Model Strategy

Build our own prediction pipeline using:

1. Poisson goals model.
2. Elo-based team strength ratings.
3. XGBoost match outcome model.
4. Probability calibration.
5. In-play prediction model when sufficient live data exists.

Models must be evaluated using chronological or time-based validation.

Track:
- Log loss.
- Brier score.
- Calibration.
- Accuracy.
- Performance by season.

Prevent data leakage. A prediction must only use information available at the prediction timestamp.

Every prediction should include:
- Match ID.
- Model version.
- Data timestamp.
- Home win probability.
- Draw probability.
- Away win probability.
- Expected home goals.
- Expected away goals.
- Scoreline distribution.

Outcome probabilities must sum to approximately 100%.

Do not claim a model is accurate without measured backtesting results.

## 7. Security Requirements

- Never commit `.env` files or API credentials.
- Use environment variables for secrets.
- Never expose API tokens to frontend code.
- Validate external API responses.
- Use safe error handling.
- Avoid logging secrets or sensitive information.
- Follow Django security best practices.
- Keep `.env.example` updated with placeholder values only.

## 8. Testing Requirements

For each implementation task:

- Add or update automated tests.
- Test API success and failure cases.
- Test validation and edge cases.
- Test data transformations.
- Test prediction probability consistency.
- Run the relevant test suite.
- Fix failures before reporting completion.

Do not claim tests passed unless you actually ran them.

## 9. Git and Development Workflow

- Inspect the existing repository before making changes.
- Read this AGENTS.md and README.md first.
- Work on a dedicated feature branch.
- Never commit directly to main.
- Keep commits focused and descriptive.
- Do not overwrite existing working functionality unnecessarily.
- Update documentation when functionality changes.
- Report changed files and test results.

## 10. Actions Requiring User Approval

Do not perform these actions without explicit user approval:

- Production deployment.
- Destructive database operations.
- Dropping or deleting important data.
- Merging into main.
- Exposing credentials or changing access permissions.
- Purchasing paid services or subscriptions.
- Major architecture changes that introduce significant costs.

## 11. Implementation Priorities

Follow this sequence unless the project lead approves a change:

1. Backend foundation and configuration.
2. Automated tests and API health checks.
3. Historical EPL data ingestion.
4. Normalized database models.
5. Data cleaning and validation.
6. Feature engineering.
7. Elo rating implementation.
8. Poisson prediction model.
9. Model evaluation and backtesting.
10. XGBoost outcome model.
11. Prediction API.
12. Next.js frontend.
13. Live data integration.
14. Monitoring and model performance dashboard.

## 12. Agent Execution Behaviour

For every task:

1. Inspect relevant existing code.
2. Explain the implementation plan briefly.
3. Implement the requested functionality.
4. Run tests and relevant quality checks.
5. Fix issues discovered.
6. Update documentation.
7. Summarize the implementation.
8. Report commands executed and actual test results.
9. Identify remaining risks and the next logical task.

Do not stop after producing a plan when implementation is requested.

If a requirement is ambiguous, ask one focused question rather than making a risky assumption.

Prioritize correctness, reproducibility, security, maintainability and measurable model performance over speed.