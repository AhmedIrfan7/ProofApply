# Website

The pages of ProofApply. They are built to plain files, which the [app](../app/README.md#as-a-website) serves together with its API.

`uv run proofapply serve` in the `app` folder builds them when they are missing or old. To build them yourself, you need Node.js 24 or newer:

```bash
npm ci --ignore-scripts
npm run build
```

The same pages also work for the [hosted version](../docs/hosting.md). They ask the API which one it is, and show the sign-in only there.
