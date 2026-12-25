import { RefreshCw } from 'lucide-react';
import { useEffect, useMemo } from 'react';
import type { ReactNode } from 'react';
import { api, hosted } from '../api/client';
import type { Language, Role, ServiceMode, SttProvider } from '../api/types';
import { translator } from '../i18n';
import { useResource } from '../hooks/useResource';
import { Header } from '../components/Header';
import { MockBadge } from '../components/MockBadge';
import { Segmented } from '../components/Segmented';

export interface Preferences {
  lang: Language;
  role: Role;
  llm: ServiceMode;
  audioMode: ServiceMode;
  sttProvider: SttProvider;
  autoReadVoiceAnswers: boolean;
  model: string;
}

export function SettingsScreen({ preferences, update, visible, status }: {
  preferences: Preferences; update: (patch: Partial<Preferences>) => void; visible: boolean; status: ReactNode;
}) {
  const { lang, role, llm, audioMode, sttProvider, model, autoReadVoiceAnswers } = preferences;
  const t = translator(lang);
  const { result, error, retry } = useResource(api.model, visible);
  const models = result?.data;
  const loaded = useMemo(() => models?.loaded.filter(name => /qwen/i.test(name)) ?? [], [models]);
  const modes = [{ value: 'local', label: t('Local') }, { value: 'cloud', label: t('Cloud') }] as const;

  useEffect(() => {
    if (!visible || !loaded.length || loaded.includes(model)) return;
    const current = models?.active && loaded.includes(models.active) ? models.active : loaded[0];
    update({ model: current });
  }, [loaded, models?.active, model, update, visible]);

  return (
    <>
      <Header title={t('Settings')} lang={lang} action={<>{result?.mock && <MockBadge lang={lang} />}{status}</>} />
      <div className="page-pad settings-page">
        {!hosted && <section className="settings-card">
          <div className="settings-heading">
            <h2>{t('Model')}</h2>
            <button className="icon-btn" onClick={retry} aria-label={t('Refresh models')} title={t('Refresh models')}>
              <RefreshCw size={17} />
            </button>
          </div>
          <Segmented<ServiceMode> label={t('Model')} value={llm} onChange={value => update({ llm: value })} options={[...modes]} />
          {llm === 'local' ? <label className="model-label">{t('Local model')}
            <select aria-label={t('Local model')} disabled={!loaded.length} onChange={event => update({ model: event.target.value })}
              value={loaded.includes(model) ? model : ''}>
              <option value="" disabled>{t('Select a model')}</option>
              {loaded.map(name => <option value={name} key={name}>{name}</option>)}
            </select>
          </label> : !!models?.cloud_model && <div className="cloud-model">
            <span>{t('Cloud model')}</span><strong><bdi>{models.cloud_model}</bdi></strong>
          </div>}
          <div className="model-status" role="status">
            {error ? t('The service is unavailable right now.') : !models ? t('Loading…')
              : llm === 'local' && !loaded.length ? t('No local models loaded.')
              : llm === 'cloud' && models.cloud_ok === false ? t('Cloud model unavailable.')
              : llm === 'cloud' && !models.cloud_model ? t('Cloud model name unavailable.') : null}
          </div>
        </section>}
        <section className="settings-card">
          <h2>{t('Audio')}</h2>
          {!hosted && <Segmented<ServiceMode> label={t('Audio')} value={audioMode} onChange={value => update({ audioMode: value })} options={[...modes]} />}
          {!hosted && audioMode === 'cloud' && <Segmented<SttProvider> label={t('Speech-to-text')} value={sttProvider}
            onChange={value => update({ sttProvider: value })}
            options={[{ value: 'google', label: 'Google' }, { value: 'openai', label: 'OpenAI' }]} />}
          <label className="audio-read-toggle">
            {t('Auto-read voice answers')}
            <input type="checkbox" role="switch" checked={autoReadVoiceAnswers}
              onChange={event => update({ autoReadVoiceAnswers: event.target.checked })} />
          </label>
        </section>
        <section className="settings-card">
          <h2>{t('Role')}</h2>
          <Segmented<Role> label={t('Role')} value={role} onChange={value => update({ role: value })}
            options={[{ value: 'staff', label: t('Staff') }, { value: 'approver', label: t('Approver') }]} />
        </section>
        <section className="settings-card">
          <h2>{t('Language')}</h2>
          <Segmented<Language> label={t('Language')} value={lang} onChange={value => update({ lang: value })}
            options={[{ value: 'en', label: 'English' }, { value: 'ar', label: 'العربية' }]} />
        </section>
      </div>
    </>
  );
}
