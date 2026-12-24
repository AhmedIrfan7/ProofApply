# Security

ProofApply handles job applications, code and API keys. Please report problems privately.

## Reporting

Use **Report a vulnerability** under this repository's Security tab. Please do not open a public issue, and do not include anyone's real personal data.

Include what you did, what happened and what you expected. We aim to reply within 7 days.

## Status

There is no released version yet, and nobody outside the project has reviewed the security. Reports about the `main` branch are welcome.

## What protects students today

| Danger | Protection |
|---|---|
| Hidden instructions in a job post, a website or code | The part that reads the web never sees the student's details or code, and the part that reads code cannot reach the web. Nothing can send messages |
| Code made to attack us | It is only read, never run, in a separate process with limits on memory and time |
| Passwords and keys in a student's project | The ones we recognise are removed before an AI model sees the code |
| One student sees the data of another | The database itself hides every row that is not the student's own. The website refuses to start with a database user that could see everything |
| Another website acts for a signed-in student | Changes are only accepted from our own pages, and the sign-in cookie cannot be read by scripts |
| Text that turns into a script in our pages | Browsers may only run the exact scripts we built |
| Our own access to a student's GitHub account | We ask for names, email addresses and public projects, and give the access back right after the sign-in |
| A stolen database | Sign-in tokens, invite codes and GitHub IDs are only in it in scrambled form. Names, email addresses and applications are readable |
| The API key of a student leaks | It is sent with each step, never saved and never logged. It can only go to a fixed list of AI services |
| Somebody uses up our money | Limits for each student, each day and in total, counted in the database before the work starts |
| Changed or weak dependencies | Fixed versions with checksums, checked for known problems when they change and every week |

Private repositories are not supported yet. The rules they have to meet first are in [D9](docs/decisions.md).
