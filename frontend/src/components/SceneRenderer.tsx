/**
 * SceneRenderer.tsx
 * narration TurnBlock 내 이미지 카드 렌더 (UI_SPEC §6.3)
 * - fade-in 0.3s ease-out
 * - 다중 이미지 placeholderIndex 순 세로 누적
 * - arrived_after_turn_complete: true → 사후 fade-in 삽입
 */

interface SceneImage {
  url: string;
  placeholderIndex: number;
  arrivedAfterComplete?: boolean;
}

interface SceneRendererProps {
  images: SceneImage[];
  fallbackBackground?: string;
}

export default function SceneRenderer({ images }: SceneRendererProps) {
  if (images.length === 0) return null;

  // placeholderIndex 오름차순 정렬
  const sorted = [...images].sort((a, b) => a.placeholderIndex - b.placeholderIndex);

  return (
    <div className="space-y-3">
      {sorted.map((img) => (
        <div
          key={img.placeholderIndex}
          className="rounded-[22px] overflow-hidden frost-card p-2 animate-fade-in"
        >
          <img
            src={img.url}
            alt={`씬 이미지 ${img.placeholderIndex}`}
            className="w-full rounded-[16px] object-cover aspect-video"
            loading="lazy"
          />
        </div>
      ))}
    </div>
  );
}
