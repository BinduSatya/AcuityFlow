# Backend image deployment

The BinduSatya/AcuityFlow workflow runs on pushes to `main` and branches under `feat/`. It builds `backend/Dockerfile` on a GitHub runner and pushes a uniquely tagged image to the private `acuityflow-backend` ECR repository in `ap-southeast-2`. The deployment uses the resulting image **digest** for the migration, API, and worker containers. These branches deploy to the same EC2 instance; the workflow concurrency group serializes deployments, so the last completed deployment determines the running version.

The GitHub runner assumes `arn:aws:iam::945379027186:role/AcuityFlowGithubBackendDeploy` with OIDC. Its trust policy accepts only `main` and `feat/*` branch subjects with GitHub's immutable owner and repository IDs (`BinduSatya@109725199/AcuityFlow@1480381464`). The ARN is stored in the `AWS_DEPLOY_ROLE_ARN` repository secret. That role can push to this ECR repository and send an SSM command to `i-0918e29148aaf4ed7`; it has no SSH key.

EC2 has the `AcuityFlowEc2Backend` instance profile. Its role gives the SSM agent access to Systems Manager and lets Docker pull from ECR through `aws ecr get-login-password`. AWS CLI is installed on the host. The instance retains its existing environment files and PostgreSQL volume.

The workflow sends `compose.yaml`, `backend/deploy/deploy-ec2.sh`, and `backend/deploy/init-postgres.sh` through SSM. The host script logs in to ECR, pulls the digest, runs migrations, starts the API and worker, and checks API container health plus `/ready` five times. A failed check prints Compose status and recent logs and makes the GitHub job fail.

The ECR repository, OIDC trust, and role policies are represented in `backend/deploy/iam/`. After a push to `main` or `feat/*`, inspect the **Deploy backend to EC2** Actions run and confirm `https://16-176-130-42.sslip.io/ready` returns ready. The earlier SSH deployment secrets are no longer used by this workflow.
