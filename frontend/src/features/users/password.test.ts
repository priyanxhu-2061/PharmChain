import { renderHook } from '@testing-library/react';
import { expect, test } from 'vitest';
import { ApiError } from '../../api/client';
import type { Write } from '../../api/useWrite';
import { type Secret, useForgetting } from './password';

// Nothing on the page shows whether it is still in memory.
test('the password that was sent is kept only while it is needed to ask again', () => {
    const secret: Secret = { field: { current: null }, sent: { current: 'an example of a password' } };
    const write = (state: Write<unknown>['state'], error: Error | null = null) => ({ state, error }) as Write<unknown>;
    const { rerender } = renderHook(props => useForgetting(secret, props), { initialProps: write('sending') });
    rerender(write('unknown'));
    expect(secret.sent.current).not.toBe('');
    rerender(write('committed'));
    expect(secret.sent.current).toBe('');

    // Also when the session had ended: the form still holds it.
    secret.sent.current = 'an example of a password';
    rerender(write('refused', new ApiError(401, 'NOT_AUTHENTICATED', 'x')));
    expect(secret.sent.current).toBe('');
});
