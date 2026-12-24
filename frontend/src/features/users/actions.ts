import type { Schemas } from '../../api/client';

export type Member = Schemas['UserOut'];
export type Action = 'password' | 'grant' | 'revoke' | 'activate' | 'deactivate';

interface Words {
    button: string;
    sending: string;
    // What is sent. The password is added where it is sent.
    change: Schemas['UserChange'];
    title: (email: string) => string;
    meaning: string;
    done: (email: string) => string;
}
// "notDone": what is so while the change is not in force.
type Change = Words & { notDone: (email: string) => string };
export const WORDS: Record<Exclude<Action, 'password'>, Change> & { password: Words } = {
    password: {
        button: 'New password', sending: 'Setting', change: {}, title: email => `New password for ${email}`,
        meaning: 'The old password stops working, and this user is signed out everywhere. Give them the new one yourself: it is not shown again.',
        done: email => `The new password of ${email} is set.`,
    },
    grant: {
        button: 'Make admin', sending: 'Saving', change: { isAdmin: true }, title: email => `Make ${email} an admin?`,
        meaning: 'An admin can add users of your organisation and change them, you included.',
        done: email => `${email} is an admin now.`,
        notDone: email => `${email} is no admin.`,
    },
    revoke: {
        button: 'Remove admin', sending: 'Saving', change: { isAdmin: false }, title: email => `Remove the admin rights of ${email}?`,
        meaning: 'This user can no longer add or change users. The account stays.',
        done: email => `${email} is no admin any more.`,
        notDone: email => `${email} is an admin.`,
    },
    activate: {
        button: 'Activate', sending: 'Activating', change: { isActive: true }, title: email => `Activate ${email}?`,
        meaning: 'This user can sign in again with the password they had.',
        done: email => `${email} is active again.`,
        notDone: email => `${email} is deactivated.`,
    },
    deactivate: {
        button: 'Deactivate', sending: 'Deactivating', change: { isActive: false }, title: email => `Deactivate ${email}?`,
        meaning: 'This user is signed out at once and cannot sign in any more. The account stays, and you can activate it again.',
        done: email => `${email} is deactivated.`,
        notDone: email => `${email} is active.`,
    },
};
// The API ends every session of the old password, this one too (app/api/deps.py).
export const OWN_PASSWORD: Pick<Words, 'title' | 'meaning' | 'done'> = {
    title: () => 'New password for yourself',
    meaning: 'The old password stops working at once. You must sign in again with the new password, here and wherever else you are signed in.',
    done: () => 'Your new password is set. You sign in with it from now on.',
};

// In the own row the API allows nothing else, so that an organisation always keeps an admin.
export const actionsFor = ({ isAdmin, isActive }: Member, own: boolean): Action[] =>
    own ? ['password'] : ['password', isAdmin ? 'revoke' : 'grant', isActive ? 'deactivate' : 'activate'];
