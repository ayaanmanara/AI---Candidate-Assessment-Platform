import { useEffect, useState } from "react";
import "./Analysis.css";

function Analysis({ candidate, selectedRepositories, taskId }) {
  const [status, setStatus] = useState("QUEUED");
  const [report, setReport] = useState(null);
  const [error, setError] = useState("");

  // ==========================================
  // QUESTION GENERATOR STATE
  // ==========================================

  const [selectedCategories, setSelectedCategories] = useState([
    "Repository-Based",
    "Code Understanding",
    "Improvement",
  ]);

  const [questionRepository, setQuestionRepository] = useState(
    selectedRepositories?.[0] || "",
  );

  const [questions, setQuestions] = useState([]);
  const [generatingQuestions, setGeneratingQuestions] = useState(false);
  const [questionError, setQuestionError] = useState("");

  // ==========================================
  // REPOSITORY Q&A STATE
  // ==========================================

  const [repositoryQuestion, setRepositoryQuestion] = useState("");
  const [repositoryAnswer, setRepositoryAnswer] = useState(null);
  const [askingRepositoryQuestion, setAskingRepositoryQuestion] = useState(false);
  const [repositoryQuestionError, setRepositoryQuestionError] = useState("");

  // ==========================================
  // ANALYSIS STATUS + REPORT
  // ==========================================

  useEffect(() => {
    if (!taskId) return;

    let interval;

    const checkStatus = async () => {
      try {
        const response = await fetch(
          `http://127.0.0.1:8000/api/v1/status/${taskId}`,
        );

        const data = await response.json();

        if (!response.ok) {
          throw new Error(data.detail || "Failed to check analysis status");
        }

        console.log("ANALYSIS STATUS:", data);

        setStatus(data.status);

        if (data.status === "COMPLETED") {
          clearInterval(interval);

          const reportResponse = await fetch(
            `http://127.0.0.1:8000/api/v1/report/${taskId}`,
          );

          const reportData = await reportResponse.json();

          if (!reportResponse.ok) {
            throw new Error(reportData.detail || "Failed to fetch report");
          }

          console.log("FINAL REPORT:", reportData);

          setReport(reportData);
        }

        if (data.status === "FAILED") {
          clearInterval(interval);
          setError(data.error || "Analysis failed.");
        }
      } catch (err) {
        console.error(err);
        clearInterval(interval);
        setError(err.message);
      }
    };

    checkStatus();

    interval = setInterval(checkStatus, 1500);

    return () => clearInterval(interval);
  }, [taskId]);

  // ==========================================
  // QUESTION CATEGORY TOGGLE
  // ==========================================

  const toggleCategory = (category) => {
    setSelectedCategories((current) =>
      current.includes(category)
        ? current.filter((item) => item !== category)
        : [...current, category],
    );
  };

  // ==========================================
  // GENERATE INTERVIEW QUESTIONS
  // ==========================================

  const generateInterviewQuestions = async () => {
    if (!questionRepository) {
      setQuestionError("Please select a repository.");
      return;
    }

    if (selectedCategories.length === 0) {
      setQuestionError("Please select at least one question category.");
      return;
    }

    try {
      setGeneratingQuestions(true);
      setQuestionError("");
      setQuestions([]);

      const response = await fetch(
        "http://127.0.0.1:8000/api/v1/generate-questions",
        {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            Accept: "application/json",
          },
          body: JSON.stringify({
            task_id: taskId,
            repository: questionRepository,
            selected_categories: selectedCategories,
          }),
        },
      );

      const data = await response.json();

      if (!response.ok) {
        throw new Error(
          data.detail || "Failed to generate interview questions.",
        );
      }

      console.log("GENERATED QUESTIONS:", data);

      setQuestions(data.questions || []);
    } catch (err) {
      console.error("QUESTION GENERATION ERROR:", err);
      setQuestionError(err.message);
    } finally {
      setGeneratingQuestions(false);
    }
  };

  // ==========================================
  // ASK A REPOSITORY QUESTION (RAG)
  // ==========================================

  const askRepositoryQuestion = async (event) => {
    event.preventDefault();

    if (!questionRepository) {
      setRepositoryQuestionError("Please select a repository.");
      return;
    }

    if (!repositoryQuestion.trim()) {
      setRepositoryQuestionError("Enter a question about the repository.");
      return;
    }

    try {
      setAskingRepositoryQuestion(true);
      setRepositoryQuestionError("");
      setRepositoryAnswer(null);

      const response = await fetch(
        "http://127.0.0.1:8000/api/v1/repository-question",
        {
          method: "POST",
          headers: {
            "Content-Type": "application/json",
            Accept: "application/json",
          },
          body: JSON.stringify({
            task_id: taskId,
            repository: questionRepository,
            question: repositoryQuestion.trim(),
          }),
        },
      );

      const data = await response.json();

      if (!response.ok) {
        throw new Error(data.detail || "Failed to answer repository question.");
      }

      setRepositoryAnswer(data);
    } catch (err) {
      console.error("REPOSITORY Q&A ERROR:", err);
      setRepositoryQuestionError(err.message);
    } finally {
      setAskingRepositoryQuestion(false);
    }
  };

  // ==========================================
  // ANALYSIS RUNNING
  // ==========================================

  if (!report && !error) {
    return (
      <main className="analysis-page">
        <nav className="analysis-navbar">
          <div>CODE//ASSESS</div>
          <div>ANALYSIS / {candidate?.username}</div>
          <div>{status}</div>
        </nav>

        <section className="analysis-loading">
          <div className="loading-label">[ STATIC ANALYSIS ENGINE ]</div>

          <h1>
            ANALYZING
            <br />
            SELECTED CODE
          </h1>

          <div className="loading-status">
            <span className="loading-dot">●</span>
            {status}
          </div>

          <div className="selected-list">
            {selectedRepositories.map((repo, index) => (
              <div key={repo}>
                <span>{String(index + 1).padStart(2, "0")}</span>
                {repo}
              </div>
            ))}
          </div>

          <p className="loading-message">
            Cloning repositories and running static analysis...
          </p>
        </section>
      </main>
    );
  }

  // ==========================================
  // ERROR
  // ==========================================

  if (error) {
    return (
      <main className="analysis-page">
        <nav className="analysis-navbar">
          <div>CODE//ASSESS</div>
          <div>ANALYSIS</div>
          <div>ERROR</div>
        </nav>

        <section className="analysis-error">
          <div>[ ANALYSIS FAILED ]</div>

          <h1>UNABLE TO COMPLETE</h1>

          <p>{error}</p>
        </section>
      </main>
    );
  }

  // ==========================================
  // FINAL REPORT
  // ==========================================

  return (
    <main className="analysis-page">
      <nav className="analysis-navbar">
        <div>CODE//ASSESS</div>

        <div>ANALYSIS / {candidate?.username}</div>

        <div>COMPLETED</div>
      </nav>

      {/* ==========================================
          REPORT HEADER
          ========================================== */}

      <section className="report-header">
        <div>
          <div className="report-label">[ FINAL ASSESSMENT ]</div>

          <h1>CODE ANALYSIS</h1>

          <p>Static analysis across selected repositories.</p>
        </div>

        <div className="overall-score">
          <span>OVERALL SCORE</span>

          <strong>{report.overall_static_score}</strong>

          <small>/ 100</small>
        </div>
      </section>

      {/* ==========================================
          JOB DESCRIPTION MATCH
          ========================================== */}

      {report.job_match && report.job_match.status !== "not_provided" && (
        <section className="job-match-panel">
          <div className="job-match-heading">
            <div>
              <span>[ JOB DESCRIPTION ANALYSIS ]</span>
              <h2>ROLE MATCH</h2>
              <p>Technical requirements matched against text found in the selected repositories.</p>
            </div>
            {report.job_match.status === "completed" && (
              <div className="job-match-score">
                <strong>{report.job_match.match_percentage ?? "—"}</strong>
                <small>{report.job_match.match_percentage == null ? "NO SKILLS" : "% MATCH"}</small>
              </div>
            )}
          </div>

          {report.job_match.status === "extraction_failed" && (
            <p className="job-match-message">{report.job_match.message}</p>
          )}

          {report.job_match.status === "completed" && (
            <>
              <div className="job-match-summary">
                <span>{report.job_match.matched_count} MATCHED</span>
                <span>{report.job_match.missing_count} NOT FOUND</span>
                <span>{report.job_match.must_have_count} MUST-HAVE</span>
                <span>{report.job_match.nice_to_have_count} NICE-TO-HAVE</span>
              </div>

              {report.job_match.required_skills?.length > 0 ? (
                <div className="job-skill-list">
                  {report.job_match.required_skills.map((skill) => (
                    <article className="job-skill-item" key={skill.name}>
                      <div className="job-skill-title">
                        <strong>{skill.name}</strong>
                        <span className={skill.matched ? "skill-found" : "skill-missing"}>
                          {skill.matched ? "FOUND IN CODE" : "NOT FOUND"}
                        </span>
                      </div>
                      <div className="job-skill-meta">
                        {skill.category.replaceAll("_", " ")} · {skill.importance.replaceAll("_", " ")}
                      </div>
                      {skill.evidence_from_jd && (
                        <p className="job-skill-reason">JD: {skill.evidence_from_jd}</p>
                      )}
                      {skill.evidence?.map((source, index) => (
                        <div className="job-skill-source" key={`${source.repository}-${source.source}-${index}`}>
                          <code>{source.repository} / {source.source}</code>
                          <span>L{source.start_line}–L{source.end_line}</span>
                        </div>
                      ))}
                    </article>
                  ))}
                </div>
              ) : (
                <p className="job-match-message">No explicit technical skills were extracted from this job description.</p>
              )}
              <p className="job-match-disclaimer">
                A skill is marked as found when its name appears in indexed repository text. This is an evidence signal, not a measure of proficiency.
              </p>
            </>
          )}
        </section>
      )}

      {/* ==========================================
          REPORT + QUESTION GENERATOR
          ========================================== */}

      <div className="analysis-content-grid">
        {/* ==========================================
            LEFT — REPOSITORIES
            ========================================== */}

        <section className="report-repositories">
          {report.repositories?.map((repo) => {
            const analysis = repo.analysis;

            if (!analysis) {
              return (
                <article className="report-repository" key={repo.name}>
                  <h2>{repo.name}</h2>

                  <p>Repository status: {repo.status}</p>
                </article>
              );
            }

            const score = analysis.static_score || {};

            return (
              <article className="report-repository" key={repo.name}>
                <div className="repository-heading">
                  <div>
                    <span>REPOSITORY</span>

                    <h2>{repo.name}</h2>
                  </div>

                  <div className="repository-score">
                    {score.total_score}

                    <small>/100</small>
                  </div>
                </div>

                {/* SCORE BARS */}

                <div className="score-section">
                  <ScoreBar
                    label="COMPLEXITY"
                    value={score.breakdown?.complexity || 0}
                    max={25}
                  />

                  <ScoreBar
                    label="STRUCTURE"
                    value={score.breakdown?.structure || 0}
                    max={20}
                  />

                  <ScoreBar
                    label="TESTING"
                    value={score.breakdown?.testing || 0}
                    max={20}
                  />

                  <ScoreBar
                    label="SECURITY"
                    value={score.breakdown?.security || 0}
                    max={20}
                  />

                  <ScoreBar
                    label="CODE SMELLS"
                    value={score.breakdown?.code_smells || 0}
                    max={15}
                  />
                </div>

                {/* CODE OVERVIEW */}

                <div className="code-overview">
                  <div>
                    <span>FILES</span>

                    <strong>{analysis.files_analyzed ?? 0}</strong>
                  </div>

                  <div>
                    <span>CODE LINES</span>

                    <strong>{analysis.total_code_lines ?? 0}</strong>
                  </div>

                  <div>
                    <span>FUNCTIONS</span>

                    <strong>{analysis.total_functions ?? 0}</strong>
                  </div>

                  <div>
                    <span>COMPLEXITY</span>

                    <strong>{analysis.total_complexity ?? 0}</strong>
                  </div>

                  <div>
                    <span>SMELLS</span>

                    <strong>{analysis.total_smells ?? 0}</strong>
                  </div>
                </div>
              </article>
            );
          })}
        </section>

        {/* ==========================================
            RIGHT — AI QUESTION GENERATOR
            ========================================== */}

        <aside className="question-generator">
          <div className="question-generator-header">
            <span>[ AI INTERVIEW MODULE ]</span>

            <h2>
              INTERVIEW
              <br />
              QUESTIONS
            </h2>

            <p>Generate repository-specific questions for the interviewer.</p>
          </div>

          {/* ==========================================
              REPOSITORY SELECTOR
              ========================================== */}

          <div className="question-control">
            <label>REPOSITORY</label>

            <select
              value={questionRepository}
              onChange={(e) => setQuestionRepository(e.target.value)}
            >
              {selectedRepositories.map((repo) => (
                <option key={repo} value={repo}>
                  {repo}
                </option>
              ))}
            </select>
          </div>

          {/* ==========================================
              QUESTION CATEGORIES
              ========================================== */}

          <div className="question-control">
            <label>QUESTION TYPES</label>

            <div className="category-list">
              {[
                "Repository-Based",
                "Code Understanding",
                "Technical Concepts",
                "Problem Solving",
                "Improvement",
                "Job Role",
              ].map((category) => (
                <label
                  className={`category-option ${
                    selectedCategories.includes(category) ? "selected" : ""
                  }`}
                  key={category}
                >
                  <input
                    type="checkbox"
                    checked={selectedCategories.includes(category)}
                    onChange={() => toggleCategory(category)}
                  />

                  <span>{category}</span>
                </label>
              ))}
            </div>
          </div>

          {/* ==========================================
              GENERATE BUTTON
              ========================================== */}

          <button
            className="generate-questions-button"
            onClick={generateInterviewQuestions}
            disabled={generatingQuestions}
          >
            {generatingQuestions ? "GENERATING..." : "GENERATE QUESTIONS →"}
          </button>

          {/* ==========================================
              QUESTION ERROR
              ========================================== */}

          {questionError && (
            <div className="question-error">{questionError}</div>
          )}

          {/* ==========================================
              REPOSITORY Q&A (RAG)
              ========================================== */}

          <section className="repository-qa">
            <div className="repository-qa-header">
              <span>[ REPOSITORY KNOWLEDGE BASE ]</span>
              <h2>ASK THE CODE</h2>
              <p>
                Ask questions about the implementation. Answers are grounded
                in retrieved repository files and include source locations.
              </p>
            </div>

            <form onSubmit={askRepositoryQuestion}>
              <label className="qa-input-label" htmlFor="repository-question">
                YOUR QUESTION
              </label>
              <textarea
                id="repository-question"
                value={repositoryQuestion}
                onChange={(event) => setRepositoryQuestion(event.target.value)}
                placeholder="e.g. How does authentication work in this project?"
                rows={4}
                maxLength={2000}
              />
              <button
                className="ask-repository-button"
                type="submit"
                disabled={askingRepositoryQuestion || !repositoryQuestion.trim()}
              >
                {askingRepositoryQuestion ? "SEARCHING CODE..." : "ASK REPOSITORY →"}
              </button>
            </form>

            {repositoryQuestionError && (
              <div className="question-error" role="alert">
                {repositoryQuestionError}
              </div>
            )}

            {repositoryAnswer && (
              <div className="repository-answer" aria-live="polite">
                {repositoryAnswer.insufficient_context && (
                  <div className="qa-context-warning">
                    INSUFFICIENT REPOSITORY EVIDENCE
                  </div>
                )}
                <div className="qa-answer-label">[ AI RESPONSE ]</div>
                <p>{repositoryAnswer.answer}</p>

                {repositoryAnswer.sources?.length > 0 && (
                  <div className="qa-sources">
                    <strong>SOURCE FILES</strong>
                    {repositoryAnswer.sources.map((source, index) => (
                      <div className="qa-source" key={`${source.source}-${source.start_line}-${index}`}>
                        <code>{source.source}</code>
                        <span>
                          L{source.start_line}–L{source.end_line}
                        </span>
                      </div>
                    ))}
                  </div>
                )}
              </div>
            )}
          </section>

          {/* ==========================================
              GENERATED QUESTION BANK
              ========================================== */}

          {questions.length > 0 && (
            <div className="generated-questions">
              <div className="generated-header">
                <span>QUESTION BANK</span>

                <strong>{questions.length} QUESTIONS</strong>
              </div>

              {questions.map((item, index) => (
                <article
                  className="question-card"
                  key={`${item.category}-${index}`}
                >
                  <div className="question-category">{item.category}</div>

                  <h3>
                    {index + 1}. {item.question}
                  </h3>

                  <p>
                    <strong>WHY:</strong> {item.reason}
                  </p>
                </article>
              ))}
            </div>
          )}
        </aside>
      </div>
    </main>
  );
}

/* ==========================================
   SCORE BAR COMPONENT
   ========================================== */

function ScoreBar({ label, value, max }) {
  const percentage = Math.min((value / max) * 100, 100);

  return (
    <div className="score-bar">
      <div className="score-bar-header">
        <span>{label}</span>

        <strong>
          {value}/{max}
        </strong>
      </div>

      <div className="score-track">
        <div className="score-fill" style={{ width: `${percentage}%` }} />
      </div>
    </div>
  );
}

export default Analysis;
