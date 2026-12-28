-- ==============================================================================
-- AI 會議記錄管理 Web App (Phase 1 內部共享 -> Phase 2 SaaS 上市演進架構)
-- Supabase PostgreSQL + JSONB + Row Level Security (RLS) 初始化腳本
-- 檔案路徑: supabase/migrations/001_init_meetings.sql
-- ==============================================================================

-- 啟用 UUID 擴充功能
CREATE EXTENSION IF NOT EXISTS "pgcrypto";

-- 建立核心 meetings 資料表
-- 其中 action_items 採用 JSONB 儲存完整的 RACI + SMART + QCD+T 結構化任務陣列
CREATE TABLE IF NOT EXISTS public.meetings (
    id UUID PRIMARY KEY DEFAULT gen_random_uuid(),
    title TEXT NOT NULL,
    meeting_date DATE NOT NULL DEFAULT CURRENT_DATE,
    departments JSONB NOT NULL DEFAULT '[]'::jsonb,
    attendees JSONB NOT NULL DEFAULT '[]'::jsonb,
    executive_summary TEXT NOT NULL DEFAULT '',
    key_decisions JSONB NOT NULL DEFAULT '[]'::jsonb,
    action_items JSONB NOT NULL DEFAULT '[]'::jsonb,
    raw_transcript TEXT NOT NULL DEFAULT '',
    source_type TEXT NOT NULL DEFAULT 'text',
    workspace_id TEXT NOT NULL DEFAULT 'internal-default',
    created_by UUID NULL,
    created_at TIMESTAMPTZ NOT NULL DEFAULT NOW(),
    updated_at TIMESTAMPTZ NOT NULL DEFAULT NOW()
);

-- 建立效能在地索引與 JSONB GIN 索引（加速跨會議 RACI / SMART / QCD+T 檢索）
CREATE INDEX IF NOT EXISTS idx_meetings_meeting_date ON public.meetings (meeting_date DESC);
CREATE INDEX IF NOT EXISTS idx_meetings_workspace_id ON public.meetings (workspace_id);
CREATE INDEX IF NOT EXISTS idx_meetings_action_items_gin ON public.meetings USING GIN (action_items);
CREATE INDEX IF NOT EXISTS idx_meetings_departments_gin ON public.meetings USING GIN (departments);

-- 自動更新 updated_at 觸發器
CREATE OR REPLACE FUNCTION public.handle_updated_at()
RETURNS TRIGGER AS $$
BEGIN
    NEW.updated_at = NOW();
    RETURN NEW;
END;
$$ LANGUAGE plpgsql SET search_path='';

DROP TRIGGER IF EXISTS trg_meetings_updated_at ON public.meetings;
CREATE TRIGGER trg_meetings_updated_at
    BEFORE UPDATE ON public.meetings
    FOR EACH ROW
    EXECUTE FUNCTION public.handle_updated_at();

-- ==============================================================================
-- Row Level Security (RLS) 資安策略設定
-- ==============================================================================
ALTER TABLE public.meetings ENABLE ROW LEVEL SECURITY;

-- Fresh installations stay closed until server access is configured.
revoke all on table public.meetings from public,anon,authenticated;
grant select,insert,update,delete on table public.meetings to service_role;
revoke all on function public.handle_updated_at() from public,anon,authenticated;
