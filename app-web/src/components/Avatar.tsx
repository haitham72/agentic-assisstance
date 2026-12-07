import { useState } from 'react';
import { mediaUrl } from '../api/client';

const colors = ['#2f6ed0', '#8947aa', '#69ad59', '#e63235', '#507a99', '#bb7a45'];

export function Avatar({ photo, initials, seed = initials, size = 50 }: {
  photo: string | null; initials: string; seed?: string; size?: number;
}) {
  const [failedPhoto, setFailedPhoto] = useState<string | null>(null);
  const index = seed === 'OM' || seed === 'P205' ? 3 : seed.split('').reduce((sum, char) => sum + char.charCodeAt(0), 0) % colors.length;
  return (
    <span className="avatar" style={{ width: size, height: size, background: colors[index], fontSize: size * 0.32 }} aria-hidden="true">
      {photo && photo !== failedPhoto
        ? <img src={mediaUrl(photo)} alt="" onError={() => setFailedPhoto(photo)} />
        : initials}
    </span>
  );
}
