/**
 * EpisodeCard.tsx
 * UI_SPEC §6.13 — 에피소드(세션) 카드
 *
 * 역할:
 *   - 썸네일 + 제목 + 턴 수 + ⋯ 메뉴 표시
 *   - 카드 클릭 → /play/:storyId + X-Session-Id 헤더 갱신 (세션 전환)
 *   - ⋯ 메뉴: [제목 변경 / 썸네일 변경 / 삭제]
 *
 * API 매핑 (API_SPEC §5.20, §5.21, §5.23):
 *   - 제목 변경: PATCH /sessions/{id} { title }
 *   - 썸네일 변경: PATCH /sessions/{id} { thumbnail_path }
 *   - 삭제: DELETE /sessions/{id} + ConfirmDialog destructive
 *   - 썸네일 갤러리: GET /sessions/{id}/thumbnails
 *
 * SPEC S-19, S-20
 */

import { useState, useRef, useEffect } from "react";
import { useRouter } from "@tanstack/react-router";
import { MoreHorizontal, GitBranch } from "lucide-react";
import { useSettings } from "../contexts/SettingsContext";
import { SimpleConfirmDialog } from "./ConfirmDialog";
import type { SessionMeta } from "./EpisodesBrowser";

// ---- Props ----

interface EpisodeCardProps {
  session: SessionMeta;
  storyId: string;
  /** 썸네일 없을 때 작품 커버 상속 */
  coverFallback: string;
  userId: string;
  activeSessionId: string;
  onDeleted: () => void;
  onUpdated: (updated: Partial<SessionMeta> & { session_id: string }) => void;
}

// ---- 유틸 ----

function relativeTime(isoStr: string | null): string {
  if (!isoStr) return "";
  const diff = Date.now() - new Date(isoStr).getTime();
  const mins = Math.floor(diff / 60000);
  if (mins < 1) return "방금 전";
  if (mins < 60) return `${mins}분 전`;
  const hours = Math.floor(mins / 60);
  if (hours < 24) return `${hours}시간 전`;
  const days = Math.floor(hours / 24);
  return `${days}일 전`;
}

// ---- 컴포넌트 ----

export default function EpisodeCard({
  session,
  storyId,
  coverFallback,
  userId,
  activeSessionId,
  onDeleted,
  onUpdated,
}: EpisodeCardProps) {
  const router = useRouter();
  const { setSession, clearSession } = useSettings();

  // ⋯ 드롭다운 상태
  const [menuOpen, setMenuOpen] = useState(false);
  const menuRef = useRef<HTMLDivElement>(null);

  // 제목 변경 인라인 편집 상태
  const [editingTitle, setEditingTitle] = useState(false);
  const [titleInput, setTitleInput] = useState(session.title);
  const titleInputRef = useRef<HTMLInputElement>(null);

  // 썸네일 변경 모달 상태
  const [thumbModalOpen, setThumbModalOpen] = useState(false);
  const [thumbThumbnails, setThumbThumbnails] = useState<ThumbnailItem[]>([]);
  const [thumbLoading, setThumbLoading] = useState(false);
  const [thumbError, setThumbError] = useState<string | null>(null);

  // 삭제 확인 다이얼로그 상태
  const [deleteDialogOpen, setDeleteDialogOpen] = useState(false);
  const [deleting, setDeleting] = useState(false);

  // ---- ⋯ 메뉴 외부 클릭 닫기 ----
  useEffect(() => {
    if (!menuOpen) return;
    const handleOutsideClick = (e: MouseEvent) => {
      if (menuRef.current && !menuRef.current.contains(e.target as Node)) {
        setMenuOpen(false);
      }
    };
    document.addEventListener("mousedown", handleOutsideClick);
    return () => document.removeEventListener("mousedown", handleOutsideClick);
  }, [menuOpen]);

  // ---- 제목 편집 시 input 포커스 ----
  useEffect(() => {
    if (editingTitle) {
      setTimeout(() => titleInputRef.current?.focus(), 30);
    }
  }, [editingTitle]);

  // ---- 카드 클릭 → 세션 전환 (SPEC S-17) ----
  const handleCardClick = async () => {
    // SettingsContext.setSession 으로 X-Session-Id 갱신
    setSession(storyId, session.session_id, userId);
    await router.navigate({
      to: "/play/$id",
      params: { id: storyId },
    });
  };

  // ---- 제목 변경 저장 (SPEC S-19, API_SPEC §5.20) ----
  const handleTitleSave = async () => {
    const newTitle = titleInput.trim();
    if (!newTitle || newTitle === session.title) {
      setEditingTitle(false);
      setTitleInput(session.title);
      return;
    }

    try {
      const res = await fetch(`/sessions/${encodeURIComponent(session.session_id)}`, {
        method: "PATCH",
        headers: {
          "Content-Type": "application/json",
          "X-User-Id": userId,
        },
        body: JSON.stringify({ title: newTitle }),
      });

      if (!res.ok) {
        console.error("[EpisodeCard] PATCH /sessions 제목 변경 실패:", res.status);
        setTitleInput(session.title);
      } else {
        onUpdated({ session_id: session.session_id, title: newTitle });
      }
    } catch (err) {
      console.error("[EpisodeCard] PATCH /sessions 네트워크 오류:", err);
      setTitleInput(session.title);
    } finally {
      setEditingTitle(false);
    }
  };

  // ---- 썸네일 변경 모달 진입 (SPEC S-19, API_SPEC §5.23) ----
  const handleOpenThumbModal = async () => {
    setMenuOpen(false);
    setThumbModalOpen(true);
    setThumbLoading(true);
    setThumbError(null);
    setThumbThumbnails([]);

    try {
      const res = await fetch(
        `/sessions/${encodeURIComponent(session.session_id)}/thumbnails`,
        {
          headers: {
            "X-User-Id": userId,
            "X-Story-Id": storyId,
          },
        }
      );

      if (res.status === 404) {
        // SESSION_NOT_FOUND
        setThumbError("세션을 찾을 수 없어요.");
        return;
      }

      if (!res.ok) {
        setThumbError("이미지를 불러오는 데 실패했어요. 다시 시도해주세요.");
        return;
      }

      const data = (await res.json()) as ThumbnailsResponse;
      setThumbThumbnails(data.thumbnails);
    } catch (err) {
      console.error("[EpisodeCard] GET /sessions/thumbnails 네트워크 오류:", err);
      setThumbError("네트워크 오류가 발생했어요.");
    } finally {
      setThumbLoading(false);
    }
  };

  // ---- 썸네일 선택 저장 (API_SPEC §5.20) ----
  const handleThumbSelect = async (imagePath: string | null) => {
    try {
      const res = await fetch(`/sessions/${encodeURIComponent(session.session_id)}`, {
        method: "PATCH",
        headers: {
          "Content-Type": "application/json",
          "X-User-Id": userId,
        },
        body: JSON.stringify({ thumbnail_path: imagePath }),
      });

      if (!res.ok) {
        console.error("[EpisodeCard] PATCH /sessions 썸네일 변경 실패:", res.status);
      } else {
        // thumbnail_url은 백엔드가 재계산하므로 썸네일 경로만 반영
        // 목록 강제 재로드를 위해 thumbnail_path 갱신
        onUpdated({
          session_id: session.session_id,
          thumbnail_path: imagePath,
          thumbnail_url: imagePath ? imagePath : coverFallback,
        });
      }
    } catch (err) {
      console.error("[EpisodeCard] PATCH /sessions 네트워크 오류:", err);
    } finally {
      setThumbModalOpen(false);
    }
  };

  // ---- 삭제 확인 (SPEC S-20, API_SPEC §5.21) ----
  const handleDeleteConfirm = async () => {
    if (deleting) return;
    setDeleting(true);

    try {
      const res = await fetch(`/sessions/${encodeURIComponent(session.session_id)}`, {
        method: "DELETE",
        headers: { "X-User-Id": userId },
      });

      if (res.status === 409) {
        // 활성 세션 삭제 시도 — 세션 전환 후 재시도 필요 (API_SPEC §5.21.4)
        console.warn("[EpisodeCard] 활성 세션 삭제 409. 다른 세션으로 전환 필요.");
        // TODO: Sonner 정식 연동 시점에 toast로 교체
        window.alert("현재 진행 중인 턴이 있어요. 잠시 후 다시 시도해주세요.");
        setDeleteDialogOpen(false);
        return;
      }

      if (!res.ok) {
        console.error("[EpisodeCard] DELETE /sessions 실패:", res.status);
        // TODO: Sonner 정식 연동 시점에 toast로 교체
        window.alert("에피소드 삭제에 실패했어요. 다시 시도해주세요.");
        setDeleteDialogOpen(false);
        return;
      }

      // 삭제 성공 → 목록에서 제거 (SPEC S-20 step 8)
      onDeleted();

      // 활성 세션이 삭제된 경우 → localStorage 정리 + 메인 화면으로 복귀 (SPEC S-20 step 9)
      if (activeSessionId === session.session_id) {
        // localStorage.vnrps.active_session 정리 → 죽은 세션 ID polling 차단
        clearSession();
        await router.navigate({ to: "/" });
      }
    } catch (err) {
      console.error("[EpisodeCard] DELETE /sessions 네트워크 오류:", err);
    } finally {
      setDeleting(false);
      setDeleteDialogOpen(false);
    }
  };

  const thumbnailSrc = session.thumbnail_url || coverFallback;
  const isActive = activeSessionId === session.session_id;

  return (
    <>
      {/* ---- 카드 본체 ---- */}
      <div
        className="relative flex flex-col rounded-[18px] overflow-hidden
                   bg-white/70 hover:bg-white/90 transition-colors
                   shadow-sm border border-black/5 group"
        style={{
          outline: isActive ? "2px solid var(--color-portal-blue)" : undefined,
          outlineOffset: isActive ? "2px" : undefined,
        }}
      >
        {/* 썸네일 영역 (클릭 → 세션 전환) */}
        <button
          onClick={handleCardClick}
          className="w-full focus:outline-none"
          aria-label={`${session.title} 에피소드 열기`}
        >
          <div
            className="w-full aspect-[4/3] bg-center bg-cover"
            style={{
              backgroundImage: `url(${thumbnailSrc})`,
              backgroundColor: "var(--color-portal-blue)",
            }}
          />
        </button>

        {/* 하단 정보 영역 */}
        <div className="p-2.5 flex-1 flex flex-col gap-0.5">
          {/* 분기 아이콘 (부모 세션이 있는 경우) */}
          {session.parent_session_id && (
            <div className="flex items-center gap-1 mb-0.5">
              <GitBranch className="h-3 w-3" style={{ color: "var(--color-ash)" }} />
              <span className="text-[10px]" style={{ color: "var(--color-ash)" }}>
                분기
              </span>
            </div>
          )}

          {/* 제목 (인라인 편집 또는 표시) */}
          {editingTitle ? (
            <input
              ref={titleInputRef}
              type="text"
              value={titleInput}
              onChange={(e) => setTitleInput(e.target.value)}
              onBlur={handleTitleSave}
              onKeyDown={(e) => {
                if (e.key === "Enter") {
                  e.preventDefault();
                  void handleTitleSave();
                }
                if (e.key === "Escape") {
                  setEditingTitle(false);
                  setTitleInput(session.title);
                }
              }}
              maxLength={100}
              className="w-full text-[12px] font-medium rounded-[8px] border border-[var(--color-portal-blue)]
                         bg-white px-1.5 py-0.5 outline-none"
              style={{ color: "var(--color-ink)", fontFamily: "var(--font-sans)" }}
            />
          ) : (
            <p
              className="text-[12px] font-medium truncate"
              style={{ color: "var(--color-ink)" }}
            >
              {session.title}
            </p>
          )}

          {/* 메타: 턴 수 + 마지막 플레이 */}
          <p className="text-[10px] truncate" style={{ color: "var(--color-ash)" }}>
            턴 {session.turn_count} · {relativeTime(session.last_played_at)}
          </p>
        </div>

        {/* ⋯ 메뉴 버튼 (카드 우측 상단) */}
        <div
          ref={menuRef}
          className="absolute top-2 right-2"
        >
          <button
            onClick={(e) => {
              e.stopPropagation();
              setMenuOpen((prev) => !prev);
            }}
            aria-label="에피소드 메뉴"
            aria-expanded={menuOpen}
            className="h-7 w-7 rounded-full bg-black/30 hover:bg-black/50 transition-colors
                       flex items-center justify-center opacity-0 group-hover:opacity-100
                       focus:opacity-100 backdrop-blur-sm"
          >
            <MoreHorizontal className="h-4 w-4 text-white" />
          </button>

          {/* 드롭다운 메뉴 */}
          {menuOpen && (
            <div
              className="absolute right-0 top-8 z-30 min-w-[140px] rounded-[14px]
                         bg-white shadow-xl border border-black/5 py-1 overflow-hidden"
              role="menu"
            >
              {/* 제목 변경 */}
              <button
                onClick={() => {
                  setMenuOpen(false);
                  setEditingTitle(true);
                  setTitleInput(session.title);
                }}
                className="w-full px-4 py-2.5 text-left text-[13px] hover:bg-black/5 transition-colors"
                style={{ color: "var(--color-ink)" }}
                role="menuitem"
              >
                제목 변경
              </button>

              {/* 썸네일 변경 */}
              <button
                onClick={handleOpenThumbModal}
                className="w-full px-4 py-2.5 text-left text-[13px] hover:bg-black/5 transition-colors"
                style={{ color: "var(--color-ink)" }}
                role="menuitem"
              >
                썸네일 변경
              </button>

              {/* 구분선 */}
              <div className="h-px bg-black/5 my-1" />

              {/* 삭제 */}
              <button
                onClick={() => {
                  setMenuOpen(false);
                  setDeleteDialogOpen(true);
                }}
                className="w-full px-4 py-2.5 text-left text-[13px] hover:bg-red-50 transition-colors text-red-500"
                role="menuitem"
              >
                삭제
              </button>
            </div>
          )}
        </div>
      </div>

      {/* ---- 썸네일 변경 모달 (SPEC S-19, API_SPEC §5.23) ---- */}
      {thumbModalOpen && (
        <ThumbGalleryModal
          loading={thumbLoading}
          thumbnails={thumbThumbnails}
          error={thumbError}
          onSelect={handleThumbSelect}
          onClose={() => setThumbModalOpen(false)}
        />
      )}

      {/* ---- 삭제 확인 다이얼로그 (SPEC S-20, UI_SPEC §6.14 destructive) ---- */}
      <SimpleConfirmDialog
        open={deleteDialogOpen}
        onClose={() => setDeleteDialogOpen(false)}
        title="에피소드를 삭제할까요?"
        description={`'${session.title}'을 영구 삭제합니다.\n모든 대화·메모리·이미지가 사라지며 복구 불가능합니다.`}
        confirmLabel={deleting ? "삭제 중..." : "삭제"}
        destructive
        onConfirm={() => void handleDeleteConfirm()}
      />
    </>
  );
}

// ---- API 타입 (API_SPEC §5.23) ----

/** GET /sessions/{session_id}/thumbnails 응답 단건 */
interface ThumbnailItem {
  turn_id: number;
  image_url: string;   // /scene/image/{turn_id}
  filename: string;    // "{turn_id}.png"
  created_at: string;  // ISO 8601
}

/** GET /sessions/{session_id}/thumbnails 전체 응답 */
interface ThumbnailsResponse {
  session_id: string;
  thumbnails: ThumbnailItem[];
}

// ---- 썸네일 갤러리 모달 ----

interface ThumbGalleryModalProps {
  loading: boolean;
  thumbnails: ThumbnailItem[];
  error: string | null;
  onSelect: (path: string | null) => void;
  onClose: () => void;
}

function ThumbGalleryModal({
  loading,
  thumbnails,
  error,
  onSelect,
  onClose,
}: ThumbGalleryModalProps) {
  // ESC 닫기
  useEffect(() => {
    const handleKey = (e: KeyboardEvent) => {
      if (e.key === "Escape") onClose();
    };
    window.addEventListener("keydown", handleKey);
    return () => window.removeEventListener("keydown", handleKey);
  }, [onClose]);

  return (
    <div
      className="fixed inset-0 z-[200] flex items-center justify-center"
      role="dialog"
      aria-modal="true"
      aria-label="썸네일 변경"
    >
      {/* 오버레이 */}
      <div
        className="absolute inset-0 bg-black/30 backdrop-blur-sm"
        onClick={onClose}
        aria-hidden="true"
      />

      {/* 모달 본체 */}
      <div className="relative frost-card w-full max-w-lg mx-6 rounded-[22px] shadow-xl overflow-hidden">
        {/* 헤더 */}
        <div className="flex items-center justify-between px-6 py-4 border-b border-black/5">
          <h2 className="text-[16px] font-semibold" style={{ color: "var(--color-ink)" }}>
            썸네일 변경
          </h2>
          {/* 기본값 복귀 버튼 (SPEC S-19: thumbnail_path: null) */}
          <button
            onClick={() => onSelect(null)}
            className="text-[13px] hover:underline"
            style={{ color: "var(--color-portal-blue)" }}
          >
            기본값으로 되돌리기
          </button>
        </div>

        {/* 갤러리 그리드 */}
        <div className="p-5 max-h-96 overflow-y-auto">
          {loading ? (
            // 로딩 상태
            <p className="text-center py-8 text-[13px]" style={{ color: "var(--color-ash)" }}>
              불러오는 중...
            </p>
          ) : error ? (
            // 에러 상태
            <p className="text-center py-8 text-[13px]" style={{ color: "var(--color-ash)" }}>
              {error}
            </p>
          ) : thumbnails.length === 0 ? (
            // 빈 상태
            <p className="text-center py-8 text-[13px]" style={{ color: "var(--color-ash)" }}>
              아직 생성된 이미지가 없어요. 진행 후 다시 시도해주세요.
            </p>
          ) : (
            // 썸네일 그리드 (turn_id 라벨 + image_url 이미지)
            <div className="grid grid-cols-3 gap-2">
              {thumbnails.map((item) => (
                <button
                  key={item.turn_id}
                  onClick={() => onSelect(`scene_cache/${item.filename}`)}
                  className="flex flex-col rounded-[12px] overflow-hidden hover:ring-2
                             hover:ring-[var(--color-portal-blue)] transition-all focus:outline-none"
                  aria-label={`턴 ${item.turn_id} 이미지 선택`}
                >
                  {/* 썸네일 이미지 */}
                  <div className="aspect-square w-full bg-black/5">
                    <img
                      src={item.image_url}
                      alt={`턴 ${item.turn_id} 씬 이미지`}
                      className="w-full h-full object-cover"
                    />
                  </div>
                  {/* turn_id 라벨 */}
                  <div
                    className="py-1 text-center text-[10px] font-medium bg-white/80"
                    style={{ color: "var(--color-ash)" }}
                  >
                    Turn {item.turn_id}
                  </div>
                </button>
              ))}
            </div>
          )}
        </div>

        {/* 푸터 */}
        <div className="flex justify-end px-6 py-4 border-t border-black/5">
          <button
            onClick={onClose}
            className="px-5 py-2.5 rounded-full text-[13px] font-medium
                       hover:bg-black/5 transition-colors border border-black/10"
            style={{ color: "var(--color-charcoal)" }}
          >
            취소
          </button>
        </div>
      </div>
    </div>
  );
}
