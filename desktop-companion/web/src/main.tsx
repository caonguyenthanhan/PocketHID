import { StrictMode } from 'react';
import { createRoot } from 'react-dom/client';
import { HubApp } from './components/HubApp';
import { PillApp } from './components/PillApp';
import './index.css';

const params = new URLSearchParams(window.location.search);
const isPillWindow = params.get('window') === 'pill';

createRoot(document.getElementById('root')!).render(
  <StrictMode>{isPillWindow ? <PillApp /> : <HubApp />}</StrictMode>,
);
