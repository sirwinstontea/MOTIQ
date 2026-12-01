import { createRoot } from 'react-dom/client';
import { createElement } from 'react';
import '@fontsource/inter/400.css';
import '@fontsource/inter/500.css';
import '@fontsource/inter/600.css';
import '@fontsource/inter/700.css';
import '@fontsource/jetbrains-mono/500.css';
import App from '../../groky-app/App';

createRoot(document.getElementById('root')!).render(createElement(App));
