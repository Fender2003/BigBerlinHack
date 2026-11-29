---
name: small-steps
description: Work in small, reviewable steps with a plan first, a check to run, and a green finish (the habits Hindsight rewards under Design and Verification). Use for any non-trivial change, refactor or new feature, or when the user says "plan first", "small steps", or "don't change too much at once".
---

# Small, verified steps

Principles: *Plan first*, *Small changes*, *Give the agent a check to run*, *Own the output*, *Finish green*.

1. **Plan.** Before editing, write a short plan: the files you will touch, in order, and how each step is checked.
   Wait for the user's OK when the change spans more than a few files.
2. **Find the check.** Identify the command that proves the work (tests, typecheck, lint, build). If none exists, say
   so and propose a minimal test.
3. **One step at a time.** Change one or two files per step (well under ~400 lines). After each step run the check and
   show the result.
4. **Review aid.** After each step list the changed files with one line each.
5. **Finish green.** Never call the task done with a failing check. If something is left, say exactly what.
