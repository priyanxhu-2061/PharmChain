export const ROLES = ['MANUFACTURER', 'DISTRIBUTOR', 'PHARMACY', 'REGULATOR'] as const;
export type Role = typeof ROLES[number];

// From the environment, where app.sh puts them.
export function accountOf(role: Role) {
    const email = process.env[`UI_EMAIL_${role}`];
    const password = process.env[`UI_PASSWORD_${role}`];
    if (!email || !password) {
        throw new Error(`UI_EMAIL_${role} or UI_PASSWORD_${role} is not set. Start these tests with: bash app.sh test-ui`);
    }
    return { email, password };
}

// Playwright's errors repeat what was typed or sent, and a failed "expect" on a page describes the
// whole page. For a step with a password or a scratch code on screen, only its name is reported.
export async function quietly<T>(step: string, work: () => Promise<T>): Promise<T> {
    try {
        return await work();
    } catch {
        throw new Error(`This step failed: ${step}. Its details are left out, because they could hold a secret.`);
    }
}
