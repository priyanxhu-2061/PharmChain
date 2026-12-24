import { Ban, CircleCheck, KeyRound } from 'lucide-react';
import { useEffect, useState } from 'react';
import { api } from '../../api/client';
import { type Reading, useReading } from '../../api/reading';
import type { Write } from '../../api/useWrite';
import { DataTable } from '../../components/DataTable';
import { canSend, isBusy, SendButton, StepDialog, useStep } from '../../components/decisions';
import { Email } from '../../components/Email';
import { LeaveWarning, unsettled } from '../../components/LeaveWarning';
import { PageTitle } from '../../components/PageTitle';
import { RowAction } from '../../components/RowAction';
import { StatusBadge } from '../../components/StatusBadge';
import { useFormErrors } from '../../components/useFormErrors';
import { useSession } from '../../session/useSession';
import { type Action, actionsFor, type Member, OWN_PASSWORD, WORDS } from './actions';
import { useAddUser } from './AddUser';
import { FindingOut, type Found, FoundOut, PasswordNotKnown } from './lostAnswer';
import { PasswordField, passwordMistake, type Secret, useForgetting, useSecret } from './password';

const USERS = 'users';

const state = ({ isActive, isAdmin }: Member) => (
    <span className="flex flex-wrap gap-x-3 gap-y-1">
        {isActive ? <StatusBadge tone="good" icon={CircleCheck}>Active</StatusBadge> : <StatusBadge tone="bad" icon={Ban}>Deactivated</StatusBadge>}
        {isAdmin && <StatusBadge tone="plain" icon={KeyRound}>Admin</StatusBadge>}
    </span>
);

function ChangeForm({ action, meaning, secret, write, reading, onSend }: {
    action: Action; meaning: string; secret: Secret; write: Write<unknown>; reading: Reading; onSend: () => void;
}) {
    const { form, errors, check } = useFormErrors<'password'>();
    const setting = action === 'password';
    return (
        <form ref={form} noValidate className="grid gap-4" onSubmit={event => {
            event.preventDefault();
            const password = setting ? passwordMistake(secret.field.current!.value) : undefined;
            if (canSend(reading, write) && check(password ? { password } : {})) {
                onSend();
            }
        }}>
            <p>{meaning}</p>
            {setting && <PasswordField label="New password" secret={secret} error={errors.password}/>}
            <SendButton reading={reading} write={write}>{write.state === 'sending' ? WORDS[action].sending : setting ? 'Set password' : WORDS[action].button}</SendButton>
        </form>
    );
}

export function UsersPage() {
    const { user } = useSession();
    // The API gives all users of the organisation at once.
    const { value: rows, error, isFetching, reading } = useReading<Member[]>(USERS, ['/users'], '/users');
    const add = useAddUser();
    // The one that was last asked about. Its request may still be open.
    const [target, setTarget] = useState<{ member: Member; action: Action } | null>(null);
    const secret = useSecret();
    const step = useStep<Member>(USERS, () => api('PATCH', `/users/${target?.member.id}`, {
        body: target?.action === 'password' ? { password: secret.sent.current } : target && WORDS[target.action].change,
    }), () => {});
    const { write, dialog } = step;
    useForgetting(secret, write);
    const [found, setFound] = useState<Found | null>(null);
    // Drops an attempt whose answer is lost, with the password that was sent.
    const drop = ({ member, action }: { member: Member; action: Action }) => {
        dialog.close();
        write.forget([member.id, action]);
    };

    const isOwn = ({ id }: Member) => id === user.id;
    const now = rows?.find(({ id }) => id === target?.member.id);
    const own = !!target && isOwn(target.member);
    // The list was read after the answer was lost, so it settles what it can show.
    useEffect(() => {
        if (write.state === 'unknown' && reading.fresh && target && target.action !== 'password') {
            setFound({ member: target.member, action: target.action, now });
            drop(target);
        }
    });
    const words = target && { ...WORDS[target.action], ...(own && OWN_PASSWORD) };
    const buttons = (member: Member) => (
        <div className="flex flex-wrap gap-2">
            {/* By their place: the focus stays when "Deactivate" becomes "Activate". */}
            {actionsFor(member, isOwn(member)).map((action, place) => (
                <RowAction key={place} label={WORDS[action].button} name={`${WORDS[action].button}: ${member.email}`} ready={reading.fresh && !isBusy(write)}
                    onClick={() => {
                        setFound(null);
                        setTarget({ member, action });
                        dialog.show();
                    }}/>
            ))}
        </div>
    );
    return (
        <>
            <LeaveWarning reason={unsettled(add.write, write)}/>
            <PageTitle title="Users">{add.button}</PageTitle>
            {add.dialog}
            {target && words && (
                <StepDialog title={words.title(target.member.email)} step={step} possible={!!now && actionsFor(now, isOwn(now)).includes(target.action)}
                    done={words.done(target.member.email)} about={write.state === 'committed' ? undefined : target.member.email}
                    unclear={target.action === 'password'
                        ? <PasswordNotKnown email={target.member.email} own={own} write={write} onDiscard={() => drop(target)}/>
                        : <FindingOut email={target.member.email} write={write} reading={reading}/>}>
                    <ChangeForm action={target.action} meaning={words.meaning} secret={secret} write={write} reading={reading} onSend={() => {
                        secret.sent.current = secret.field.current?.value ?? '';
                        // Without the password: see password.tsx.
                        write.submit([target.member.id, target.action]);
                    }}/>
                </StepDialog>
            )}
            {found && <FoundOut found={found}/>}
            <DataTable label="Users" rowKey={({ id }) => id} empty="No users yet."
                list={{ rows, error, loading: !rows && isFetching, reload: reading.again }}
                columns={[
                    {
                        // On a phone everything stands below the address: the columns do not fit beside it.
                        head: 'User',
                        cell: member => (
                            <>
                                <p className="wrap-anywhere"><Email address={member.email}/></p>
                                {isOwn(member) && <p className="text-sm text-quiet">You</p>}
                                <div className="mt-2 grid gap-3 sm:hidden">{state(member)}{buttons(member)}</div>
                            </>
                        ),
                    },
                    { head: 'State', notOnPhone: true, cell: state },
                    { head: 'Change', notOnPhone: true, cell: buttons },
                ]}/>
        </>
    );
}
