// Runs once before all tests. Every wrong password is tried only once here, and no test starts
// then: after five failures the API blocks an email address for 15 minutes.
import { type FullConfig, request } from '@playwright/test';
import { accountOf, quietly, type Role, ROLES } from './accounts';

export default async function checkAccounts(config: FullConfig) {
    const { baseURL, ignoreHTTPSErrors } = config.projects[0].use;
    const client = await request.newContext({ baseURL, ignoreHTTPSErrors });
    const faults: string[] = [];
    async function check(role: Role) {
        const { email, password } = accountOf(role);
        const answer = await quietly(`ask ${baseURL} to sign in ${email}`, () => client.post('/api/v1/auth/login', { data: { email, password } }));
        if (!answer.ok()) {
            faults.push(`${email}: ${({ 401: 'the email address or the password is wrong', 429: 'too many failed sign-ins, wait 15 minutes' })[answer.status()] ?? `the API answered ${answer.status()}`}`);
            return;
        }
        const { user } = await answer.json();
        if (user.role !== role || !user.isAdmin) {
            faults.push(`${email}: must be an admin of the ${role.toLowerCase()}`);
        }
    }
    try {
        await Promise.all(ROLES.map(check));
    } finally {
        await client.dispose();
    }
    if (faults.length) {
        throw new Error(`No test was run.\n${faults.join('\n')}`);
    }
}
