# Before you open the PR

Finding the issue is the easy part. A PR gets merged when the reviewer can see that the problem was real, that the change fixes it, and that nothing else moved. Do these in order. They are written for the person with the code on their machine, or for Claude working in that checkout with their permission.

## 0. Is there room?
Run `scout.py --run <run> status`. If you already have three open PRs in this repo, or as many as its contributing guide allows, finish one first. Reviewers have the same hours however many you open.

## 1. Reproduce it on today's code
- Update the base branch first: `git fetch` and start from `origin/<base>`. Old issues are often fixed already, and nobody closed them.
- Follow the steps in the issue and write down what you see. If it doesn't happen, stop: say so in the issue, with your version and platform. That is a useful comment and costs the maintainer nothing.

## 2. Make sure the tests run *your* code
Tests that load an old build or an installed copy pass or fail for reasons that have nothing to do with you. Check once, before you trust any result:

| Stack | Check |
|---|---|
| Python | `python -c "import pkg; print(pkg.__file__)"` prints a path inside your checkout. If not: `pip install -e .` |
| Node monorepo | See where the package's `main` / `exports` point. If it's `dist/` or `lib/`, build that package again after **every** change |
| JVM, .NET | Run the tests through the build tool, not against a jar or DLL built earlier |
| Docker | Is the source mounted, or was it copied in when the image was built? If copied, rebuild |
| Any | Put a deliberate error in the function you're changing. The tests must break. Then take it out |

The last one works everywhere and takes a minute.

## 3. Prove the test (bug fixes)
A test that passes with the fix proves little on its own. It has to fail without it, and for the right reason.

1. Commit or stage the new test and the fix as separate changes.
2. Take out the fix only, and keep the test: `git stash push -- <source files>`, or `git checkout origin/<base> -- <source files>`.
3. Run the new test. **It must fail, and the message must describe the bug in the issue.** An import error, a missing fixture, a timeout or a typo is a failure for the wrong reason.
4. Put the fix back (`git stash pop`, or `git checkout HEAD -- <source files>`) and run it again. It must pass.
5. **Add a control.** Write a second test, or a second assertion, for a nearby case that was never broken. It must pass both with and without the fix. If the control fails without the fix too, your test is measuring its own setup, not the bug.
6. If the new test passes without the fix, it doesn't cover the bug. Change the test, not the fix.

Keep the two results: "fails on `main` with `<message>`, passes with this change" is the most convincing line a PR description can have. Only write it if you ran both.

For a new feature there is nothing to fail first. Test the behaviour you agreed on in the issue, plus one case where the feature is off or unused, to show the old behaviour is the same. For docs, build or preview them and check the links.

## 4. Run what CI runs
- Find the commands in `.github/workflows` or the contributing guide: tests, linter, formatter, type check. Run those, at least for the part you touched.
- Read your own diff from top to bottom. Remove debug output, unrelated formatting and files you didn't mean to change.

## 5. Write the description
- What was wrong, why, and what you changed. Link the issue the way the repo wants it (`Fixes #123`).
- How you tested it, with the two results from step 3.
- Fill in the PR template honestly. Tick only what you did, and leave the rest unticked with a short reason.
- **AI help:** follow the repo's policy. If it asks for disclosure, disclose. If it wants your own words, write them yourself. Never hide it.
- Sign the CLA, or sign off your commits, when the repo asks.

## 6. After you open it
Run `scout.py --run <run> status` every day or two. It tells you whose move it is:

| It says | Do this |
|---|---|
| Merge conflict | Update your branch from the base, resolve, run the tests again, push |
| Failed check | Open the log. If it's yours, fix it. If the same check fails on other PRs too, say so in one line and leave it |
| Changes asked for | Answer every comment: what you changed, or why not. Push, then use "Re-request review" |
| Runs waiting for approval | Nothing. First-time contributors' test runs often need a maintainer to start them. Until then, *no checks failed* doesn't mean *the checks passed* |
| CLA not signed | Sign it, or the PR won't be looked at |
| Quiet for two weeks | One polite comment, once. Then pick your next issue in another repo |

If you can't finish it, say so and close it, so that someone else can.
