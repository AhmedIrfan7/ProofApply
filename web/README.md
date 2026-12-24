# Website

The pages of ProofApply. They are built to plain files, which the [app](../app/README.md#as-a-website) serves together with its API.

You need Node.js 24 or newer.

```bash
npm ci
npm run build
```

Then start the app from the `app` folder and open the address it prints:

```bash
uv run proofapply serve --model gemma4:e4b
```

The same pages also work for the [hosted version](../docs/hosting.md). They ask the API which one it is, and show the sign-in only there.
