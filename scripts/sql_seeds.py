"""Seed + test pairs for the Ask-your-history SQL model (distil labs question-answering task).

Every target query is executed against the local history (chDB) before export, so a broken seed fails here.
Writes data/sql-upload/{train,test}.jsonl, job_description.json and config.yaml.

    .venv/bin/python scripts/sql_seeds.py [--db /tmp/dev.chdb]
"""
from __future__ import annotations

import argparse
import json
import shutil
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from hindsight import analytics, nl2sql, store  # noqa: E402

PK = "'pasted a secret/credential into the prompt'"

# (today, question, sql). Train: varied dates and phrasings. Test: different questions, today = 2026-11-29.
TRAIN = [
    ("2026-11-29", "How did I do today?",
     "SELECT project, day_score, prompt_craft, design, debugging, verification, security FROM reviews WHERE day = toDate('2026-11-29')"),
    ("2026-11-20", "What was my average score yesterday?",
     "SELECT round(avg(day_score), 1) AS avg_score FROM reviews WHERE day = toDate('2026-11-20') - 1"),
    ("2026-11-29", "What's my average day score over the past week?",
     "SELECT round(avg(day_score), 1) AS avg_score FROM reviews WHERE day >= toDate('2026-11-29') - 6"),
    ("2026-10-15", "Average security score this month?",
     "SELECT round(avg(security), 1) AS avg_security FROM reviews WHERE day >= toStartOfMonth(toDate('2026-10-15'))"),
    ("2026-11-29", "Which project has my best average score?",
     "SELECT project, round(avg(day_score), 1) AS avg_score FROM reviews GROUP BY project ORDER BY avg_score DESC LIMIT 1"),
    ("2026-11-29", "Which project did I spend the most days on?",
     "SELECT project, count() AS days FROM reviews GROUP BY project ORDER BY days DESC LIMIT 1"),
    ("2026-09-03", "How many days did I work on promptIQ?",
     "SELECT count() AS days FROM reviews WHERE project = 'promptIQ'"),
    ("2026-11-29", "Average score per project",
     "SELECT project, round(avg(day_score), 1) AS avg_score, count() AS days FROM reviews GROUP BY project ORDER BY avg_score DESC"),
    ("2026-11-29", "Show my verification score by month",
     "SELECT toStartOfMonth(day) AS month, round(avg(verification), 1) AS avg_verification FROM reviews GROUP BY month ORDER BY month"),
    ("2026-11-29", "Is my security getting better over time?",
     "SELECT toStartOfWeek(day, 1) AS week, round(avg(security), 1) AS avg_security, count() AS days FROM reviews WHERE security IS NOT NULL GROUP BY week ORDER BY week"),
    ("2026-11-29", "How many times did I paste a secret into a prompt?",
     "SELECT count() AS times FROM findings WHERE kind = 'pasted a secret/credential into the prompt'"),
    ("2026-11-29", "When did I last paste an API key?",
     "SELECT project, day, message FROM findings WHERE kind = 'pasted a secret/credential into the prompt' ORDER BY day DESC LIMIT 1"),
    ("2026-11-29", "What are my most common mistakes?",
     "SELECT kind, dimension, count() AS times FROM findings WHERE positive = 0 GROUP BY kind, dimension ORDER BY times DESC LIMIT 10"),
    ("2026-10-31", "What were my most common mistakes this month?",
     "SELECT kind, count() AS times FROM findings WHERE positive = 0 AND day >= toStartOfMonth(toDate('2026-10-31')) GROUP BY kind ORDER BY times DESC LIMIT 10"),
    ("2026-11-29", "What are my strengths?",
     "SELECT kind, dimension, count() AS times FROM findings WHERE positive = 1 GROUP BY kind, dimension ORDER BY times DESC LIMIT 10"),
    ("2026-11-29", "How many tests did I run in total?",
     "SELECT sum(test_runs) AS test_runs FROM reviews"),
    ("2026-11-29", "How many tests did I run last week?",
     "SELECT sum(test_runs) AS test_runs FROM reviews WHERE day >= toStartOfWeek(toDate('2026-11-29'), 1) - 7 AND day < toStartOfWeek(toDate('2026-11-29'), 1)"),
    ("2026-11-29", "On what share of days where I changed code did I run tests?",
     "SELECT round(100 * countIf(test_runs > 0) / count(), 1) AS pct_with_tests FROM reviews WHERE lines_changed > 0"),
    ("2026-11-29", "List the days where I changed code but never ran tests",
     "SELECT project, day, lines_changed FROM reviews WHERE lines_changed > 0 AND test_runs = 0 ORDER BY day DESC LIMIT 20"),
    ("2026-11-29", "Which day had the most failed commands?",
     "SELECT project, day, failed_commands FROM reviews ORDER BY failed_commands DESC LIMIT 1"),
    ("2026-11-29", "Total lines changed per project",
     "SELECT project, sum(lines_changed) AS lines_changed FROM reviews GROUP BY project ORDER BY lines_changed DESC"),
    ("2026-11-29", "What was my worst day?",
     "SELECT project, day, day_score, summary FROM reviews WHERE day_score IS NOT NULL ORDER BY day_score ASC LIMIT 1"),
    ("2026-11-29", "Show my 5 best days",
     "SELECT project, day, day_score FROM reviews WHERE day_score IS NOT NULL ORDER BY day_score DESC LIMIT 5"),
    ("2026-11-29", "On which weekday do I score best?",
     "SELECT dateName('weekday', day) AS weekday, round(avg(day_score), 1) AS avg_score, count() AS days FROM reviews GROUP BY weekday ORDER BY avg_score DESC LIMIT 1"),
    ("2026-11-29", "How many prompts did I send per month?",
     "SELECT toStartOfMonth(day) AS month, sum(turns) AS prompts FROM reviews GROUP BY month ORDER BY month"),
    ("2026-11-29", "How did my hackathon projects score?",
     "SELECT project, round(avg(day_score), 1) AS avg_score, count() AS days FROM reviews WHERE project ILIKE '%hack%' GROUP BY project ORDER BY avg_score DESC"),
    ("2026-11-29", "Compare my prompt craft and debugging scores",
     "SELECT round(avg(prompt_craft), 1) AS avg_prompt_craft, round(avg(debugging), 1) AS avg_debugging FROM reviews"),
    ("2026-11-29", "Which area am I weakest in?",
     "SELECT round(avg(prompt_craft), 1) AS prompt_craft, round(avg(design), 1) AS design, round(avg(debugging), 1) AS debugging, round(avg(verification), 1) AS verification, round(avg(security), 1) AS security FROM reviews"),
    ("2026-11-29", "How often did I make huge single-turn edits?",
     "SELECT count() AS times, uniqExact(day) AS days FROM findings WHERE kind = 'one turn changed N lines (hard to review)'"),
    ("2026-11-29", "Which projects had risky commands?",
     "SELECT project, count() AS times FROM findings WHERE kind = 'risky command run' GROUP BY project ORDER BY times DESC"),
    ("2026-11-29", "Did I ever use plan mode?",
     "SELECT project, day FROM findings WHERE kind = 'used plan mode before letting the agent edit' ORDER BY day DESC LIMIT 20"),
    ("2026-11-29", "How many times did I repeat the same prompt in BigBerlinHack?",
     "SELECT count() AS times FROM findings WHERE kind = 'repeated the same prompt instead of adding information' AND project = 'BigBerlinHack'"),
    ("2026-11-29", "Security mistakes per project",
     "SELECT project, count() AS mistakes FROM findings WHERE dimension = 'security' AND positive = 0 GROUP BY project ORDER BY mistakes DESC"),
    ("2026-11-29", "Good habits versus mistakes by month",
     "SELECT toStartOfMonth(day) AS month, countIf(positive = 1) AS good_habits, countIf(positive = 0) AS mistakes FROM findings GROUP BY month ORDER BY month"),
    ("2026-11-29", "On how many different days did I code in October?",
     "SELECT uniqExact(day) AS days FROM reviews WHERE toYear(day) = 2026 AND toMonth(day) = 10"),
    ("2026-11-29", "What did I work on last month?",
     "SELECT project, count() AS days, round(avg(day_score), 1) AS avg_score FROM reviews WHERE day >= toStartOfMonth(toDate('2026-11-29')) - INTERVAL 1 MONTH AND day < toStartOfMonth(toDate('2026-11-29')) GROUP BY project ORDER BY days DESC"),
    ("2026-11-29", "Projects where I scored below 50 on average",
     "SELECT project, round(avg(day_score), 1) AS avg_score FROM reviews GROUP BY project HAVING avg_score < 50 ORDER BY avg_score"),
    ("2026-11-29", "Which project has the most failed test runs?",
     "SELECT project, count() AS failed_test_runs FROM findings WHERE kind = 'test run failed' GROUP BY project ORDER BY failed_test_runs DESC LIMIT 1"),
    ("2026-11-29", "Show the summary of my last CBD day",
     "SELECT day, day_score, summary FROM reviews WHERE project = 'CBD' ORDER BY day DESC LIMIT 1"),
    ("2026-11-29", "How many projects have I worked on?",
     "SELECT uniqExact(project) AS projects FROM reviews"),
    ("2026-11-29", "Days with a security score of 2 or lower",
     "SELECT project, day, security FROM reviews WHERE security <= 2 ORDER BY day DESC LIMIT 20"),
    ("2026-11-29", "What share of my days included a detailed prompt with acceptance criteria?",
     "SELECT round(100 * (SELECT uniqExact(key) FROM findings WHERE kind = 'detailed prompt with constraints or acceptance criteria') / count(), 1) AS pct FROM reviews"),
    ("2026-11-29", "Rank my projects by testing score",
     "SELECT project, round(avg(verification), 1) AS avg_verification FROM reviews WHERE verification IS NOT NULL GROUP BY project ORDER BY avg_verification DESC"),
    ("2026-11-29", "How many days did I score above 80?",
     "SELECT count() AS days FROM reviews WHERE day_score > 80"),
    ("2026-11-29", "Average prompts per day per project",
     "SELECT project, round(avg(turns), 1) AS avg_prompts FROM reviews GROUP BY project ORDER BY avg_prompts DESC"),
]

TEST = [
    ("What was my average day score?", "SELECT round(avg(day_score), 1) AS avg_score FROM reviews"),
    ("How did I do yesterday?", "SELECT project, day_score FROM reviews WHERE day = toDate('2026-11-29') - 1"),
    ("Which project has my worst average score?",
     "SELECT project, round(avg(day_score), 1) AS avg_score FROM reviews GROUP BY project ORDER BY avg_score ASC LIMIT 1"),
    ("How many days did I spend on CBD?", "SELECT count() AS days FROM reviews WHERE project = 'CBD'"),
    ("Average debugging score per project",
     "SELECT project, round(avg(debugging), 1) AS avg_debugging FROM reviews GROUP BY project ORDER BY avg_debugging DESC"),
    ("How has my prompt craft changed month by month?",
     "SELECT toStartOfMonth(day) AS month, round(avg(prompt_craft), 1) AS avg_prompt_craft FROM reviews GROUP BY month ORDER BY month"),
    ("How many times did I run a risky command?", "SELECT count() AS times FROM findings WHERE kind = 'risky command run'"),
    ("Which project did I paste the most secrets in?",
     "SELECT project, count() AS times FROM findings WHERE kind = 'pasted a secret/credential into the prompt' GROUP BY project ORDER BY times DESC LIMIT 1"),
    ("Top 3 mistakes I make", "SELECT kind, count() AS times FROM findings WHERE positive = 0 GROUP BY kind ORDER BY times DESC LIMIT 3"),
    ("What good habits did I show in November?",
     "SELECT kind, count() AS times FROM findings WHERE positive = 1 AND toYear(day) = 2026 AND toMonth(day) = 11 GROUP BY kind ORDER BY times DESC"),
    ("Total test runs per project",
     "SELECT project, sum(test_runs) AS test_runs FROM reviews GROUP BY project ORDER BY test_runs DESC"),
    ("How many days did I change code without running tests?",
     "SELECT count() AS days FROM reviews WHERE lines_changed > 0 AND test_runs = 0"),
    ("What was my best day?",
     "SELECT project, day, day_score FROM reviews WHERE day_score IS NOT NULL ORDER BY day_score DESC LIMIT 1"),
    ("Which day did I change the most lines?",
     "SELECT project, day, lines_changed FROM reviews ORDER BY lines_changed DESC LIMIT 1"),
    ("How many different projects did I touch in November?",
     "SELECT uniqExact(project) AS projects FROM reviews WHERE toYear(day) = 2026 AND toMonth(day) = 11"),
    ("Average score this month", "SELECT round(avg(day_score), 1) AS avg_score FROM reviews WHERE day >= toStartOfMonth(toDate('2026-11-29'))"),
    ("How many prompts did I send in total?", "SELECT sum(turns) AS prompts FROM reviews"),
    ("Which weekday do I score worst on?",
     "SELECT dateName('weekday', day) AS weekday, round(avg(day_score), 1) AS avg_score FROM reviews GROUP BY weekday ORDER BY avg_score ASC LIMIT 1"),
    ("How many failed commands did I have per month?",
     "SELECT toStartOfMonth(day) AS month, sum(failed_commands) AS failed_commands FROM reviews GROUP BY month ORDER BY month"),
    ("Days where my verification score was 1",
     "SELECT project, day FROM reviews WHERE verification = 1 ORDER BY day DESC LIMIT 20"),
    ("How often did I share error output with the agent?",
     "SELECT count() AS times FROM findings WHERE kind = 'shared concrete error output with the agent'"),
    ("Mistakes per area", "SELECT dimension, count() AS mistakes FROM findings WHERE positive = 0 GROUP BY dimension ORDER BY mistakes DESC"),
    ("Projects with an average security score below 3",
     "SELECT project, round(avg(security), 1) AS avg_security FROM reviews GROUP BY project HAVING avg_security < 3 ORDER BY avg_security"),
    ("What's my average design score on promptIQ?",
     "SELECT round(avg(design), 1) AS avg_design FROM reviews WHERE project = 'promptIQ'"),
    ("Show my last 5 days with their scores",
     "SELECT project, day, day_score FROM reviews ORDER BY day DESC LIMIT 5"),
    ("When did I last ask the agent for a plan?",
     "SELECT project, day FROM findings WHERE kind = 'asked for a plan, trade-offs or structure' ORDER BY day DESC LIMIT 1"),
    ("How many days did I score under 40?", "SELECT count() AS days FROM reviews WHERE day_score < 40"),
    ("Weekly average score", "SELECT toStartOfWeek(day, 1) AS week, round(avg(day_score), 1) AS avg_score FROM reviews GROUP BY week ORDER BY week"),
    ("Which project did I send the most prompts in?",
     "SELECT project, sum(turns) AS prompts FROM reviews GROUP BY project ORDER BY prompts DESC LIMIT 1"),
    ("How many screenshots did I attach as context?",
     "SELECT count() AS times FROM findings WHERE kind = 'attached N screenshot(s)/image(s) as context'"),
]

SYNTH = (
    "Each input is a developer's question about their own AI-coding history, in the exact format: 'Today: YYYY-MM-DD', "
    "a line 'Projects: ' with 5-50 comma-separated project folder names, a blank line, then 'Question: ' and the question. "
    "Vary today's date across 2025-2027 and invent realistic project names (repos, hackathons, courses, scratch folders). "
    "Questions are casual, sometimes terse or lowercase, as typed or spoken to an assistant: scores, areas, trends, "
    "habits and mistakes, tests, lines changed, prompts, failed commands, days, weekdays, projects, date ranges. "
    "The answer is one ClickHouse SELECT over the two tables in the task description that follows every convention "
    "there, using the given date as a literal and project names exactly as listed. No explanation or code fences.")

VALIDATE = (
    "Check the example as a careful ClickHouse engineer would. Read the task description's schema and conventions, "
    "the date and project list in the input, and the question; write the correct query yourself, then compare.\n"
    "Reject the example if any of these hold:\n"
    "- the input does not follow 'Today: <date>', 'Projects: <names>', blank line, 'Question: <one question>';\n"
    "- the answer would not return what the question asks (wrong column, filter, date range, aggregation, grouping, "
    "ordering, or a missing LIMIT 1 for 'which ... most');\n"
    "- it breaks a convention: today() or now() instead of the date literal, wrong week/month boundaries, a finding "
    "kind that is not in the list, a project name not in the input list (except ILIKE for partial names);\n"
    "- it uses a table or column not in the schema, or is not valid ClickHouse SQL;\n"
    "- it is not a single SELECT (or WITH ... SELECT), or contains explanation, comments or code fences;\n"
    "- the question is ambiguous so that two reasonable queries give different results.\n"
    "Accept otherwise.")

JUDGE = ("Output 'good' if the predicted SQL would return the same result as the reference SQL on the schema in the task "
         "description for the given date and projects (equivalent queries, aliases, formatting, extra helpful columns and "
         "column order are fine), and the output is only SQL with no explanation or code fences. Otherwise output 'bad'.")

CONFIG = """# distil labs config for the Ask-your-history SQL model (separate from the reviewer).
# Short outputs (one SELECT), so a small student and 3 epochs, as in the distil-labs/hackathon text-to-sql example.
base:
  task: question-answering
  student_model_name: Qwen3.5-0.8B
  teacher_model_name: zai.glm-5.3-low-thinking
  llm_num_parallel_requests: 32
  random_seed: 7

synthgen:
  train_generation_target: 1000
  validation_instructions: >-
""" + "\n".join("    " + ln for ln in VALIDATE.splitlines()) + """
  mutators:
    - name: topic
      values:
        - "day and area scores: averages, best/worst, thresholds"
        - "habits and mistakes from the findings table (specific kinds, counts, last time)"
        - "activity: tests run, lines changed, prompts sent, failed commands"
        - "projects: rankings, comparisons, one named project, partial names"
        - "trends over time: by week or month, weekdays"
      target_distribution: [3, 3, 2, 2, 2]
    - name: time
      values:
        - "no time range (all history)"
        - "a relative range: today, yesterday, past N days, this/last week, this/last month"
        - "a named month or year"
      target_distribution: [3, 3, 1]
    - name: phrasing
      values:
        - "a full question"
        - "terse or lowercase, like a search box"
        - "spoken and casual, with filler words"
      target_distribution: [3, 2, 1]

tuning:
  num_train_epochs: 3
  max_completion_length: 384

evaluation:
  llm_as_a_judge_model_name: zai.glm-5.3-low-thinking
"""


def row(today: str, question: str, sql: str, projects):
    return {"messages": [{"role": "user", "content": nl2sql.prompt(question, today, projects)},
                         {"role": "assistant", "content": sql}]}


def main() -> None:
    ap = argparse.ArgumentParser()
    ap.add_argument("--db", default=None, help="chDB path to validate against (default: data/hindsight.chdb)")
    ap.add_argument("--out", default=str(ROOT / "data" / "sql-upload"))
    a = ap.parse_args()
    if a.db:
        analytics.DB_PATH = Path(a.db)
    reviews = store.load_reviews()
    analytics.sync(reviews)
    projects = sorted({r["project"] for r in reviews})
    bad = 0
    for today, q, sql in TRAIN + [("2026-11-29", q, s) for q, s in TEST]:
        why = nl2sql.guard(sql)
        try:
            rows = analytics.query(reviews, sql, {})
            print(f"{len(rows):>3} rows  {q}" + (f"  [guard: {why}]" if why else ""))
            bad += bool(why)
        except Exception as exc:  # noqa: BLE001 - report every broken seed
            bad += 1
            print(f"FAIL  {q}: {str(exc).splitlines()[0][:160]}")
    if bad:
        raise SystemExit(f"{bad} seed(s) failed")
    out = Path(a.out)
    shutil.rmtree(out, ignore_errors=True)
    out.mkdir(parents=True)
    with open(out / "train.jsonl", "w") as f:
        for t, q, s in TRAIN:
            f.write(json.dumps(row(t, q, s, projects)) + "\n")
    with open(out / "test.jsonl", "w") as f:
        for q, s in TEST:
            f.write(json.dumps(row("2026-11-29", q, s, projects)) + "\n")
    (out / "job_description.json").write_text(json.dumps(
        {"task_description": nl2sql.TASK, "llm_as_a_judge_instructions": JUDGE,
         "synthetic_data_generation_instructions": SYNTH}, indent=1))
    (out / "config.yaml").write_text(CONFIG)
    print(f"wrote {len(TRAIN)} train / {len(TEST)} test to {out}")


if __name__ == "__main__":
    main()
