// The page that a buyer opens at /verify. It is built apart from the staff application and shares
// no session code with it.
import '@fontsource/fira-sans/400.css';
import '@fontsource/fira-sans/600.css';
import '../theme.css';
import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import { startOffline } from './offline/start';
import { VerifyApp } from './VerifyApp';

const root = document.getElementById('root')!;
// The plain sentence of verify.html. If drawing fails, React leaves nothing, so it is put back.
const plain = [...root.childNodes];
createRoot(root, { onUncaughtError: () => root.replaceChildren(...plain) }).render(<StrictMode><VerifyApp/></StrictMode>);
void startOffline();
