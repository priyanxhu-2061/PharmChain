import { useNavigate } from 'react-router';
import { PageTitle } from '../../components/PageTitle';
import { PackCodeForm } from './PackCodeForm';

export function FindPackPage() {
    const navigate = useNavigate();
    return (
        <>
            <PageTitle title="Pack history"/>
            {/* Only the code: an address is kept in the browser's history and in server logs. */}
            <PackCodeForm button="Show history" onFound={code => void navigate(`/packs/${code}`)}/>
        </>
    );
}
