import { useCallback, useEffect, useState } from 'react';
import type { Category } from './api/types';
import { BackendStatus } from './components/BackendStatus';
import { FloatingMic } from './components/FloatingMic';
import { Nav } from './components/Nav';
import type { Tab } from './components/Nav';
import { hosted } from './api/client';
import { useAssistant } from './hooks/useAssistant';
import { useBackendStatus } from './hooks/useBackendStatus';
import { dubaiToday, translator } from './i18n';
import { AssistantScreen } from './screens/AssistantScreen';
import { DetailScreen } from './screens/DetailScreen';
import type { DetailTarget } from './screens/DetailScreen';
import { HomeScreen } from './screens/HomeScreen';
import { PeopleScreen } from './screens/PeopleScreen';
import { ProfileScreen } from './screens/ProfileScreen';
import { RequestsScreen } from './screens/RequestsScreen';
import { SettingsScreen } from './screens/SettingsScreen';
import type { Preferences } from './screens/SettingsScreen';

type Page =
  | { kind: 'home' | 'people' | 'settings' | 'assistant' }
  | { kind: 'requests'; category?: Category; focus?: boolean; date?: string }
  | { kind: 'detail'; target: DetailTarget }
  | { kind: 'profile'; reference: string };

// Hosted: the model and audio switches are fixed by the server.
function storedPreferences(): Preferences {
  const preferences = savedPreferences();
  return hosted ? { ...preferences, llm: 'cloud', audioMode: 'cloud', sttProvider: 'google' } : preferences;
}

function savedPreferences(): Preferences {
  try {
    const value = JSON.parse(localStorage.getItem('assistance-preferences') ?? '{}');
    return {
      role: value.role === 'approver' ? 'approver' : 'staff',
      lang: value.lang === 'ar' ? 'ar' : 'en',
      llm: value.llm === 'cloud' ? 'cloud' : 'local',
      audioMode: value.audioMode === 'cloud' ? 'cloud' : 'local',
      sttProvider: value.sttProvider === 'openai' ? 'openai' : 'google',
      autoReadVoiceAnswers: value.autoReadVoiceAnswers !== false,
      model: typeof value.model === 'string' ? value.model : '',
    };
  } catch {
    return { role: 'staff', lang: 'en', llm: 'local', audioMode: 'local', sttProvider: 'google', autoReadVoiceAnswers: true, model: '' };
  }
}

export function App() {
  const [preferences, setPreferences] = useState(storedPreferences);
  const { lang, role } = preferences;
  const [pages, setPages] = useState<Page[]>([{ kind: 'home' }]);
  const [asOf, setAsOf] = useState(dubaiToday);
  const assistant = useAssistant(preferences);
  const backend = useBackendStatus();
  const status = <BackendStatus {...backend} lang={lang} />;
  const current = pages.at(-1)!;
  const assistantOpen = current.kind === 'assistant';
  const active = ['home', 'requests', 'people', 'settings'].includes(pages[0].kind) ? pages[0].kind as Tab : null;

  useEffect(() => {
    document.documentElement.lang = lang;
    document.documentElement.dir = lang === 'ar' ? 'rtl' : 'ltr';
    try { localStorage.setItem('assistance-preferences', JSON.stringify(preferences)); } catch { /* Storage can be disabled. */ }
  }, [lang, preferences]);

  const update = useCallback((patch: Partial<Preferences>) => setPreferences(value => ({ ...value, ...patch })), []);

  function push(page: Page) {
    setPages(previous => [...previous, page]);
  }

  function back() {
    setPages(previous => previous.length > 1 ? previous.slice(0, -1) : [{ kind: 'home' }]);
  }

  function select(tab: Tab) {
    setPages(previous => previous.length === 1 && previous[0].kind === tab ? previous : [{ kind: tab }]);
  }

  function showAssistant() {
    setPages(previous => previous.at(-1)?.kind === 'assistant' ? previous : [...previous, { kind: 'assistant' }]);
  }

  const detail = (id: string) => push({ kind: 'detail', target: { id } });
  const profile = (reference: string) => push({ kind: 'profile', reference });

  function render(page: Page) {
    switch (page.kind) {
      case 'home': return <HomeScreen lang={lang} role={role} open={detail} onDate={setAsOf} status={status}
        browse={(category, focus, date) => setPages([{ kind: 'requests', category, focus, date }])} />;
      case 'requests': return <RequestsScreen lang={lang} role={role} asOf={asOf} initial={page.category}
        autofocus={page.focus} initialDate={page.date} open={detail} />;
      case 'people': return <PeopleScreen lang={lang} open={profile} />;
      case 'profile': return <ProfileScreen reference={page.reference} {...{ lang, role, back }} open={detail} />;
      case 'detail': return <DetailScreen target={page.target} {...{ lang, role, back, profile }} />;
      case 'settings': return <SettingsScreen preferences={preferences} update={update} visible={current === page} status={status} />;
      case 'assistant': return <AssistantScreen {...{ lang, role, assistant, back, status }} open={target => push({ kind: 'detail', target })} />;
    }
  }

  return (
    <main className={`phone${assistantOpen ? ' assistant-open' : ''}${hosted ? ' hosted' : ''}`}>
      {hosted && <p className="synthetic-label">{translator(lang)('Synthetic data · invented people, not real cases')}</p>}
      {pages.map((page, index) => <div key={`${index}-${page.kind}`} className="screen-layer"
        ref={element => { if (element) element.inert = index !== pages.length - 1; }}
        aria-hidden={index !== pages.length - 1 || undefined}>
        {render(page)}
      </div>)}
      <Nav selected={active} select={select} lang={lang} />
      <FloatingMic lang={lang} active={assistantOpen} listening={assistant.phase === 'Listening'} busy={assistant.busy}
        open={showAssistant} listen={assistant.listen} stop={assistant.stop} />
    </main>
  );
}
