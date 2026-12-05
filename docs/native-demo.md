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

Start as Alex and open Mira Patel’s November review. Mira transferred from Atlas Operations to Nova Commerce during the review period, so Daniel and Priya each have a separate feedback assignment for her. Sign in as each manager and submit their project feedback. Sign in again as Alex to enter formal ratings and publish the result. Mira can open the publication, acknowledge the displayed revision and download it when private object storage is configured.

A fresh seed sets the review deadline at least 14 days ahead. An already seeded database keeps its existing records and user edits.

Each project has an active and a closed sprint, nine tickets with varied states, comments, work entries, evidence, leave and allocation examples, sprint snapshots, a retrospective, and a simulated GitHub repository. The repository connections have polling and writes disabled. Repository issue records are examples only; no network request is made by the seed.

To inspect counts or rerun the idempotent seed, use the commands in [backend/README.md](../backend/README.md#populate-the-native-demo). The separate legacy `/api/v1` JSON demo uses different accounts and data.
