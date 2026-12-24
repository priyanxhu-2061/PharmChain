// Browser tests on the running application, started by "bash app.sh test-ui".
import { defineConfig } from '@playwright/test';

// On a failure Playwright would describe the page in a file, which could hold scratch codes. This
// switches that off, except for a failed "expect" on a page: see quietly() in e2e/support/accounts.ts.
process.env.PLAYWRIGHT_NO_COPY_PROMPT = '1';

export default defineConfig({
    testDir: 'e2e',
    globalSetup: './e2e/support/checkAccounts.ts',
    outputDir: 'build/test-ui',
    preserveOutput: 'never',
    reporter: 'list',
    fullyParallel: true,
    workers: 4,
    forbidOnly: true,
    // Several writes to the ledger follow each other, and each waits for a block.
    timeout: 180_000,
    expect: { timeout: 30_000 },
    use: {
        baseURL: 'https://localhost:5173',
        // The certificate is self-signed. This holds for the browser of these tests only.
        ignoreHTTPSErrors: true,
        viewport: { width: 1440, height: 900 },
        actionTimeout: 30_000,
        // They would hold passwords and scratch codes.
        trace: 'off',
        video: 'off',
        screenshot: 'off',
        // Unset: the Chromium that "npx playwright install" has put in its own folder.
        launchOptions: { executablePath: process.env.CHROMIUM_PATH || undefined },
    },
});
