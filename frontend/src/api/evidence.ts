/** 命中证据单 / 原文证据视图 / 签字 / 风险接收结论 的接口封装。 */
import { request } from './client'
import type { ActionResult } from '@/data/types'

export interface EvidenceStatute {
  条文编号: string
  法规名称: string
  发布单位: string
  条文内容: string
  [key: string]: unknown
}

export interface ClassificationRule {
  编码: string
  名称: string
  分类结论: string
  风险等级: string
  解释: string
  [key: string]: unknown
}

export interface OverlapInfo {
  证据编号: string
  信号类型: string
  规则来源: string
  区间: string
}

export interface EvidenceHit {
  id: number
  证据编号: string
  信号类型: string
  命中文字: string
  起始位置: number
  结束位置: number
  字符区间: string
  规则编码: string
  规则名称: string
  规则来源: string
  来源类型: string
  适用条文: EvidenceStatute[]
  分类规则: ClassificationRule
  所在句子: string
  赔偿原句: string
  更正记录: CorrectionRecord[]
  签字编号?: string
  签字状态?: string
  // 英文别名（后端同时返回）
  evidence_id?: number
  evidence_no?: string
  signal_type?: string
  start: number
  end: number
  range: [number, number]
  matched_text: string
  rule_code: string
  rule_source: string
  source_kind: string
  statutes?: EvidenceStatute[]
  classification?: ClassificationRule
  sentence?: string
  compensation_sentence?: string
  range_valid?: boolean
  corrected?: boolean
  overlaps?: OverlapInfo[]
  [key: string]: unknown
}

export interface CorrectionRecord {
  时间: string
  操作人: string
  原因: string
  更正前: { 起始位置: number; 结束位置: number; 命中文字: string }
  更正后: { 起始位置: number; 结束位置: number; 命中文字: string }
}

export interface SignatureRecord {
  id: number
  签字编号: string
  状态: string
  证据id: number
  证据编号: string
  信号类型: string
  命中文字: string
  起始位置: number
  结束位置: number
  字符区间: string
  规则编码: string
  规则来源: string
  来源类型: string
  适用条文: EvidenceStatute[]
  分类规则: ClassificationRule
  原文快照: string
  原句快照: string
  条款编号: string
  评估编号: string
  复核编号: string
  签字人: string
  签字意见: string
  签字时间: string
  退回记录: Array<{ 时间: string; 操作人: string; 原因: string; 动作: string }>
  核验记录: Array<{ 时间: string; 操作人: string; 原因: string; 动作: string }>
  // 英文别名
  sign_no: string
  status: string
  evidence_no: string
  start: number
  end: number
  matched_text: string
  rule_code: string
  classification?: ClassificationRule
  statutes?: EvidenceStatute[]
  original_text: string
  sentence: string
  signer?: string
  signed_at?: string
  basis?: Record<string, unknown>
  [key: string]: unknown
}

export interface EvidenceSheet {
  ok: boolean
  generated_at?: string
  clause: {
    id: number
    条款编号: string
    条款内容: string
    条款分类?: string
    负责人?: string
    status?: string
    [key: string]: unknown
  }
  original_text: string
  text_length: number
  sentences: Array<{ index: number; start: number; end: number; text: string }>
  hits: EvidenceHit[]
  total: number
  sources: Array<{ 规则编码: string; 规则来源: string; 来源类型: string; 信号类型: string }>
  statutes: EvidenceStatute[]
  risk: { id: number; 评估编号: string; 条款编号: string; 风险等级: string; [key: string]: unknown } | null
  review: {
    id: number
    复核编号: string
    原评估结果: string
    复核意见: string
    最终结论: string
    负责人?: string
    status?: string
    [key: string]: unknown
  } | null
  signatures: SignatureRecord[]
}

export interface ReceiveResult {
  ok: boolean
  replayed?: boolean
  message: string
  risk?: unknown
  receipt: {
    接收时间: string
    签字编号: string
    签字id: number
    是否仍可采用: boolean
    核验原因: string[]
    定位: {
      经办人原文: string
      条款编号: string
      字符区间: string
      命中文字: string
      命中来源: string
      分类规则: ClassificationRule
    }
    重放: boolean
  }
  assessment: {
    applicable: boolean
    reasons: string[]
    current_hit?: EvidenceHit
  }
  signature: SignatureRecord
}

export interface SignResponse extends ActionResult {
  replayed?: boolean
  signature: SignatureRecord
  签字编号?: string
}

async function jsonOrThrow<T>(path: string, init?: RequestInit): Promise<T> {
  const response = await request(path, init)
  const payload = (await response.json()) as T & { ok?: boolean; message?: string }
  if (!response.ok) {
    throw new Error(payload.message || `接口返回 ${response.status}`)
  }
  return payload
}

export interface SheetLocator {
  clause_id?: string | number
  clause_no?: string
  risk_id?: string | number
  risk_no?: string
  review_id?: string | number
  review_no?: string
}

export function sheetQuery(locator: SheetLocator): string {
  const params = new URLSearchParams()
  for (const [key, value] of Object.entries(locator)) {
    if (value !== undefined && value !== null && String(value) !== '') {
      params.set(key, String(value))
    }
  }
  const qs = params.toString()
  return `/api/evidence/sheet${qs ? `?${qs}` : ''}`
}

export function fetchEvidenceSheet(locator: SheetLocator = {}): Promise<EvidenceSheet> {
  return jsonOrThrow<EvidenceSheet>(sheetQuery(locator))
}

export function addEvidenceHit(body: Record<string, unknown>): Promise<{ ok: boolean; message: string; hit: EvidenceHit }> {
  return jsonOrThrow(`/api/evidence/hits`, {
    method: 'POST',
    body: JSON.stringify(body),
  })
}

export function correctEvidenceHit(
  hitKey: string | number,
  body: { start: number; end: number; reason?: string; actor?: string },
): Promise<{ ok: boolean; message: string; hit: EvidenceHit }> {
  return jsonOrThrow(`/api/evidence/hits/${encodeURIComponent(String(hitKey))}/correct`, {
    method: 'POST',
    body: JSON.stringify(body),
  })
}

export function signEvidence(body: Record<string, unknown>): Promise<SignResponse> {
  return jsonOrThrow<SignResponse>('/api/evidence/sign', {
    method: 'POST',
    body: JSON.stringify(body),
  })
}

export function fetchSignature(signKey: string): Promise<{ ok: boolean; signature: SignatureRecord }> {
  return jsonOrThrow(`/api/evidence/signatures/${encodeURIComponent(signKey)}`)
}

export function signatureAction(
  signKey: string,
  action: string,
  reason?: string,
): Promise<{ ok: boolean; message: string; signature: SignatureRecord }> {
  return jsonOrThrow(`/api/evidence/signatures/${encodeURIComponent(signKey)}/actions`, {
    method: 'POST',
    body: JSON.stringify({ action, reason }),
  })
}

export function receiveRiskConclusion(
  riskKey: string | number,
  body: { sign_no?: string; 签字编号?: string },
): Promise<ReceiveResult> {
  return jsonOrThrow(`/api/risk_result/${encodeURIComponent(String(riskKey))}/receive`, {
    method: 'POST',
    body: JSON.stringify(body),
  })
}

export function updateModuleEntry(
  key: string,
  id: number,
  values: Record<string, string>,
): Promise<ActionResult> {
  return jsonOrThrow<ActionResult>(`/api/${key}/${id}`, {
    method: 'PATCH',
    body: JSON.stringify({ values }),
  })
}
