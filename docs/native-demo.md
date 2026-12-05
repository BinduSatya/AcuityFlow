# Native PostgreSQL demo

These accounts are loaded in both the local Docker Compose database and the PostgreSQL database on the AcuityFlow EC2 host. Use the shared password `AcuityFlowDemo!2026` at the hosted Vercel frontend or at `http://localhost:5173` after starting the local frontend with `npm run dev` from `frontend`. The local Vite proxy points to `http://localhost:18080` through `frontend/.env`. All addresses below are synthetic and cannot receive email.

| Name | Email | Role | Project |
| --- | --- | --- | --- |
| Alex Morgan | `admin.native-demo@example.test` | Admin | Both |
| Priya Shah | `manager_nova.native-demo@example.test` | Manager | Nova Commerce |
| Daniel Reed | `manager_atlas.native-demo@example.test` | Manager | Atlas Operations |
| Mira Patel | `mira.native-demo@example.test` | Employee | Nova Commerce |
| Leo Chen | `leo.native-demo@example.test` | Employee | Nova Commerce |
| Sam Rivera | `sam.native-demo@example.test` | Employee | Nova Commerce |
| Taylor Brooks | `taylor.native-demo@example.test` | Employee | Nova Commerce |
| Jordan Lee | `jordan.native-demo@example.test` | Employee | Atlas Operations |
| Avery Singh | `avery.native-demo@example.test` | Employee | Atlas Operations |
| Casey Kim | `casey.native-demo@example.test` | Employee | Atlas Operations |

Start as Alex to see both projects and the November review cycle. Switch to Priya or Daniel to see manager scope, ticket assignments, sprint history, and feedback assignments. Switch to Mira or Jordan to see employee scope, assigned tickets, check-ins, notifications, and submitted self-review examples.

Each project has an active and a closed sprint, nine tickets with varied states, comments, work entries, evidence, leave and allocation examples, sprint snapshots, a retrospective, and a simulated GitHub repository. The repository connections have polling and writes disabled. Repository issue records are examples only; no network request is made by the seed.

To inspect counts or rerun the idempotent seed, use the commands in [backend/README.md](../backend/README.md#populate-the-native-demo). The separate legacy `/api/v1` JSON demo uses different accounts and data.
