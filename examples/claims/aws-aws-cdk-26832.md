# Claim draft: aws-s3: Unable to Disable ACLs for Access Log Bucket

https://github.com/aws/aws-cdk/issues/26832 · `aws/aws-cdk` · rank #4 · score 73.7 (Fit 72%, Landability 62%, Effort S, Resume value High)

> **Draft only. Nothing has been posted.** Re-read the issue, edit this, and post it yourself if it still fits. Delete this file if you decide not to take the issue.

Labels: none

## Before you post

- [ ] Re-read the thread: checked on 2026-12-15 with no assignee, no open PR and no recent claim. Re-check: things move fast.
- [ ] Base branch: `main`; PR template `.github/PULL_REQUEST_TEMPLATE.md` has 1 checkbox to fill.
- [ ] Setup: Node/yarn monorepo, devcontainer, roughly 4.9 GB on disk (Medium cost).

## Draft comment

```markdown
Hi! I'd like to work on this.

My understanding: Using a bucket with object ownership BUCKET_OWNER_ENFORCED as a server access log bucket fails at synth, because CDK falls back to the LogDeliveryWrite ACL unless a feature flag is set.

Plan:
1. Make `allowLogDelivery()` use the bucket-policy branch when the target bucket's object ownership is `BUCKET_OWNER_ENFORCED`, even with the feature flag off. Other buckets keep today's behaviour.
2. Add a unit test with the flag off: the template has a bucket policy and no `AccessControl`.
3. Mention it in the README section on access logs.

Does limiting it to `BUCKET_OWNER_ENFORCED` sound right to you?
```

_Edit it so it sounds like you: drop anything you're not sure about, add what you found when reproducing._

## Your plan

1. Reproduce with the snippet in the issue and the flag `@aws-cdk/aws-s3:serverAccessLogsUseBucketPolicy` off
2. In `packages/aws-cdk-lib/aws-s3/lib/bucket.ts`, make `allowLogDelivery()` take the bucket-policy branch when the target bucket's object ownership is BUCKET_OWNER_ENFORCED
3. Add a unit test in `packages/aws-cdk-lib/aws-s3/test/bucket.test.ts` with the flag off: a BucketPolicy is created and AccessControl is absent
4. Update the README section on access log delivery with a bucket policy

## Why this issue

- **Why it's landable:** A maintainer wrote that they would accept a contribution; AWS's triage automation reproduced it on the latest release on 2026-12-14 and described the fix and the test
- **Watch out for:** Most outside PRs/issues get no human maintainer reply; Only 8% of outside PRs/issues got a maintainer reply within 7 days; Opened 3.3 years ago — check it still applies; Large repo with slow reviews; the old workaround (a feature flag) exists, so it may wait
- **First step:** Comment that you'd like to take it and will limit the change to buckets with BUCKET_OWNER_ENFORCED

- **Reviewer check:** Read the whole thread and searched the repo's PRs on 2026-12-15: no PR, no claim; confirmed `allowLogDelivery()` still has the fallback on main.
