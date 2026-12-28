import { Email } from '../../components/Email';
import { useSession } from '../../session/useSession';

// A user of the regulator, and whether it is the one who reads this.
export function Person({ email }: { email: string }) {
    const { user } = useSession();
    return <span className="wrap-anywhere"><Email address={email}/>{email === user.email && ' (you)'}</span>;
}
