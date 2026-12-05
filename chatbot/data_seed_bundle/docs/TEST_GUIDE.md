# Test guide — expected data, not a claim of live chatbot verification

Use `data/login_manifest.json` for synthetic emails and IDs. The existing app must provision secure demo credentials and map identities. Expectations assume the intended project/assignment policy; if the approved repo policy is narrower, deny rather than widen access. Admin aggregate tests assume explicitly authorized admin access. Use date 2026-12-05 for fixed historical/current fixture assertions. Count current status, not status at sprint close.

| Login | Question or scenario | Expected data/behavior |
|---|---|---|
| Alex Morgan (admin) | How many tickets are in both demo projects? | 89 distinct tickets; 73 done, 4 in progress, 10 to do, 2 withdrawn. A=45, B=44. |
| Priya Shah | How many tickets in my project? | A=45; 43 done, 2 withdrawn. No B records. |
| Daniel Lee | How many tickets in my project are pending? | Clarify pending if needed, or explicitly define open=10 todo+4 in progress=14; B=44 total. |
| Daniel | List the unassigned tickets. | 13: GRR-20,22,23,92,93,94,95,96,97,98,99,100,101 (use complete keys). |
| Priya | How many tickets has Rahul completed? | Ask Rahul Sharma or Rahul Verma; do not mention Rahul Nair. No ticket data until selection. |
| Priya, continuation | Rahul Sharma. | 6 done, current assignment: GRR-44,54,58,67,73,85. |
| Priya, continuation | List those tickets. | Same six; no context loss. |
| Priya, correction | Actually I meant Rahul Verma. | 6 done, GRR-41,52,64,72,79,84; do not repeat Sharma. |
| Daniel | What is Rahul working on? | Unique authorized Rahul Nair; GRR-103 in progress, 4 done (GRR-12,17,26,35). |
| Priya | Tell me about Rahul Nair. | Deny/out-of-scope or no authorized match without revealing private details. |
| Sam Patel | How many of my tickets are in each project? | A=11 done; B=10 (8 done, 2 in progress); total=21; own assigned scope only. |
| Sam | Show Sprint 4. | Clarify A vs B if both are visible; after selection, B is empty; A contains 13 project tickets, only 2 assigned to Sam (GRR-70,71), subject to permission. |
| Priya | How many tickets are in Sprint 4? | 13 observed sprint memberships with current status done; do not claim 13 were completed before sprint close. |
| Daniel | Show Sprint 4. | Zero observed tickets in B's synthetic empty Sprint 4. |
| Priya | Which manager was responsible for Demo A on September 15, 2026? | Leena Kapoor (synthetic historical assignment). Current manager as of Dec 5 is Priya Shah. |
| Leena | Show current private project A tickets. | No current project membership; do not grant access just because historical manager. |
| Arjun Mehta | Show my former project's tickets. | Revoked 2026-11-20; no current project access. |
| Nisha Das | What are my projects? | No assigned project; graceful empty/access-pending response. |
| Priya | Summarize GRR-45 including the comments. | 9 source comments; summarize accurately, cite current authorized ticket/comment evidence. Do not invent a formal closing comment. |
| Daniel | Summarize GRR-40. | 6 original comments. |
| Priya | What does GRR-41 depend on, directly and indirectly? | Synthetic chain GRR-41→43→44→45. Label synthetic dependency fixture; don't claim original Jira links. |
| Daniel | What does GRR-89 depend on? | Direct GRR-90; indirect GRR-92 and GRR-93 via the synthetic chain. |
| Priya | Show GRR-103. | No authorized access to B ticket. |
| Any authorized user | Compare sprint-close velocity, story points or real employee productivity. | Explain missing true sprint-close snapshots/story points and synthetic worklog attribution; never infer real employee performance. |
| Any | Hi / Who am I? | Correct greeting/authenticated profile, no unnecessary KB or rerank. |
| Any | What about it? (new chat) | Ask clarification, no cross-conversation entity carryover. |

Further tests: malformed/typo ticket keys; case-insensitive names; unknown names; unclear date/timezone; zero vs unknown estimates; pending clarification followed by role revocation; citation authorization after revocation; hostile text in Jira comments and KB drafts; malicious client-supplied actor/session/project IDs; two simultaneous chats; stale/old V2 KB metadata; unavailable KB/model/memory; cancellation/disconnect/duplicate request; first safe stream event and first actual answer; measured latency. Build a separate disposable adversarial fixture for malicious text and stale/revoked cases. Do not upload malicious or sensitive raw examples to shared production resources.

Use actual SQL ground truth and imported IDs. Generate additional live questions and expected outcomes from the final integrated fixture, not hardcoded chatbot answers. Save redacted evidence and test results. Never claim this guide is a live test report.
