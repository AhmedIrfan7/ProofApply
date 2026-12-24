# Run ProofApply for other people

This sets up the website where students sign in with GitHub. For yourself, you do not need any of it: [run it on your own computer](../app/README.md).

**Nobody has done this from start to end yet.** The container and the database rules are tested on every change. The Azure setup is only checked without an account.

## What you need

| | For | Cost |
|---|---|---|
| [Neon](https://neon.com) or another Postgres 16 or newer | Accounts and saved applications | Free plan |
| [GitHub OAuth App](https://github.com/settings/developers) | Sign-in | Free |
| Azure account | The website | $0 for about 100 hours a month in which somebody uses it |
| Two AI services | One writes, another one checks | You pay for what the free applications use, $10 at most |
| [Tavily](https://tavily.com) | Company research | 1,000 free searches a month |

You also need Docker, [Terraform](https://developer.hashicorp.com/terraform/install) and the [Azure command line](https://learn.microsoft.com/cli/azure/install-azure-cli) on your computer.

## 1. Container

On GitHub, open **Actions → publish → Run workflow**. It builds the container, tries it and puts it on `ghcr.io`. Its address is shown at the end. Then make the package public in its settings, so that Azure can read it.

## 2. Secrets

Write these into a file outside this repository, such as `~/proofapply.env`. Only you should be able to read it (`chmod 600`).

```bash
PROOFAPPLY_SECRET=        # openssl rand -hex 32
PROOFAPPLY_APP_PASSWORD=  # openssl rand -hex 24
PROOFAPPLY_OWNER_DATABASE=postgresql://OWNER:PASSWORD@HOST/DATABASE?sslmode=verify-full
```

**Never change `PROOFAPPLY_SECRET` later.** Accounts and invite codes depend on it. Keep a copy in your password manager.

Leave out the comments: Docker would read them as part of the value.

## 3. Database

```bash
docker run --rm --env-file ~/proofapply.env IMAGE database
```

This creates the tables and a user called `proofapply_app`. The website signs in as this user, which can only see the rows of one student at a time. The website refuses to start with a user that can see everything, such as the owner.

Run the same command after every update. It changes nothing if there is nothing to change.

## 4. Azure

Make a file `infra/azure/mine.tfvars`. Git ignores it.

```hcl
subscription_id = "..."
image           = "ghcr.io/ahmedirfan7/proofapply:..."
alert_email     = "you@example.com"
budget_start    = "2027-03-01"

models = {
  model       = "claude-haiku-5-5"
  url         = "https://api.anthropic.com/v1"
  price       = [0.10, 0.50]
  judge_model = "gpt-6-luna"
  judge_url   = "https://api.openai.com/v1"
  judge_price = [0.10, 0.50] # Check today's prices. They decide when the $10 are used up.
}

secret               = "the same as PROOFAPPLY_SECRET"
database             = "postgresql://proofapply_app:APP_PASSWORD@HOST/DATABASE?sslmode=verify-full"
github_client_id     = "leave this for step 5"
github_client_secret = "leave this for step 5"
api_key              = "..."
judge_api_key        = "..."
tavily_api_key       = "..."
```

```bash
az login
```

```bash
cd infra/azure && terraform init
```

```bash
terraform apply -var-file=mine.tfvars
```

Terraform lists what it will create and asks before it does anything. At the end it prints the address of the website and the callback URL.

Terraform saves everything it knows in `terraform.tfstate`, also the secrets. Git ignores the file. Keep it private, and do not lose it.

## 5. Sign-in

[Register an OAuth App](https://github.com/settings/applications/new) with the two addresses from step 4. Do not use "Device Flow". Put its client ID and a new client secret into `mine.tfvars` and run `terraform apply` again.

## 6. Invite codes

```bash
docker run --rm --env-file ~/proofapply.env IMAGE invites 40
```

Each code gives one GitHub account 3 free applications. There are never more than 40 codes. They are shown once, because the database only has a scrambled form.

## Limits

| Limit | Value |
|---|---|
| Free applications for one student | 3 |
| New versions of each free application | 2 |
| Invite codes | 40 |
| Money for all free applications together | $10, then only own API keys work |
| Runs for one student in a day | 20 |
| Screenshots for one student in a day | 24 parts |
| Applications at the same time | 2, and one for each student |
| Memory for reading one student's projects | 600 MB |
| Time for one step of an application | 20 minutes |
| Longest answer of an AI model | 12,000 tokens |

The limits on students and money are in the database. The website's own user cannot raise them.

Also set a spending limit at each AI service. Then a mistake in our code cannot cost more than that.

## If something goes wrong

- **Turn it off:** `terraform apply -var-file=mine.tfvars -destroy`. The database stays.
- **An API key leaked:** revoke it at the service first, then put the new one into `mine.tfvars` and apply.
- **`PROOFAPPLY_SECRET` leaked:** somebody who also has a copy of the database could find out which GitHub accounts are in it. It does not let them sign in, and does not show them the codes. After a change, every student gets a new empty account, old applications can no longer be reached, and codes that are left stop working.
- **A student asks for their data to be deleted:** they can do it on the website. If they cannot sign in, delete the row in `students` with their GitHub name. The database then deletes their applications too.
