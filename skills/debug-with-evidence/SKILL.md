---
name: debug-with-evidence
description: Debug from evidence instead of guessing - reproduce, read the exact error, form one hypothesis at a time, fix the root cause, and prove it with a test (the habits Hindsight rewards under Debugging). Use when the user reports a bug, a failing test, an error message, or says "it's broken" / "fix it".
---

# Debug with evidence

Principles: *Reproduce first*, *Evidence first*, *Hypothesis-driven*, *Root cause*.

1. **Get the evidence.** If the user only said "it's broken" / "fix it", ask for (or find) the exact error, the
   failing command and what they expected. Do not start changing code on a guess.
2. **Reproduce.** Run the failing command or write a minimal failing test. Show the output.
3. **One hypothesis at a time.** State it, check it (log, print, narrow input), and say whether it held.
4. **Fix the root cause**, not the symptom. Explain the cause in one sentence.
5. **Prove it.** Run the reproduction again (and the test suite) and show it passing. Keep the regression test.
