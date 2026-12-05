<template>
  <section class="evidence-page" data-testid="evidence-view">
    <header class="page-head">
      <div>
        <h2>命中证据单 · 原文证据视图</h2>
        <p class="page-desc">
          展示模型命中的汉字字符范围、各自的规则来源与适用条文，再呈现相关赔偿原句；
          圈选赔偿信号后签字，可按签字编号反查签字当时的句子与分类规则。
        </p>
      </div>
      <div class="page-actions">
        <RouterLink class="btn" to="/review" data-testid="back-to-review">回到人工复核</RouterLink>
        <button class="btn" type="button" data-testid="add-whole-candidate" :disabled="busy || !sheet" @click="addWholeCandidate">
          加整句候选证据
        </button>
        <button class="btn primary" type="button" data-testid="open-candidate" :disabled="busy || !sheet" @click="openCandidate">
          新增候选证据
        </button>
      </div>
    </header>

    <form class="locate-bar" data-testid="locate-bar" @submit.prevent="locateByKey">
      <label class="locate-type">
        <span>定位方式</span>
        <select v-model="locateType" data-testid="locate-type">
          <option value="auto">自动识别编号</option>
          <option value="clause">条款编号</option>
          <option value="risk">风险评估编号</option>
          <option value="review">复核编号</option>
          <option value="sign">签字编号</option>
        </select>
      </label>
      <input
        v-model="locateKey"
        class="locate-input"
        data-testid="evidence-locate-input"
        placeholder="输入 CLAU / RISK / REVI / SIGN 编号或记录 id"
      />
      <button class="btn primary" type="submit" data-testid="evidence-locate">定位证据单</button>
      <button class="btn ghost" type="button" data-testid="evidence-reload" @click="reloadCurrent">刷新</button>
    </form>

    <p v-if="notice" class="notice" :class="notice.kind" role="status" data-testid="evidence-notice">{{ notice.text }}</p>
    <p v-if="loading" class="hint" role="status" data-testid="evidence-loading">正在读取命中证据…</p>
    <div v-if="loadError" class="error-box" data-testid="evidence-error">
      <span class="error-text">{{ loadError }}</span>
      <button class="btn" type="button" data-testid="evidence-retry" @click="reloadCurrent">重试</button>
    </div>

    <template v-if="sheet">
      <div class="context-row">
        <article class="context-card" data-testid="sheet-context">
          <span class="ctx-label">关联条款</span>
          <strong data-testid="sheet-clause-no">{{ sheet.clause.条款编号 || '—' }}</strong>
          <span>{{ sheet.clause.条款分类 || '未分类' }} · 经办人 {{ sheet.clause.负责人 || '—' }}</span>
        </article>
        <article class="context-card">
          <span class="ctx-label">风险评估</span>
          <strong data-testid="sheet-risk-no">{{ sheet.risk?.评估编号 || '未生成' }}</strong>
          <span v-if="sheet.risk">{{ sheet.risk.风险等级 }} 级 · 条款 {{ sheet.risk.条款编号 }}</span>
          <span v-else>条款登记时自动生成</span>
        </article>
        <article class="context-card">
          <span class="ctx-label">人工复核</span>
          <strong data-testid="sheet-review-no">{{ sheet.review?.复核编号 || '未关联' }}</strong>
          <span class="ctx-line">{{ sheet.review?.最终结论 || sheet.review?.复核意见 || '可在复核模块登记后关联' }}</span>
        </article>
        <article class="context-card">
          <span class="ctx-label">证据单概览</span>
          <strong data-testid="sheet-source-count">{{ sheet.sources.length }} 个规则来源 / {{ sheet.hits.length }} 处命中</strong>
          <span>原文 {{ sheet.text_length }} 个字符，区间按字符下标计</span>
        </article>
      </div>

      <div class="evidence-grid">
        <!-- 左：原文证据视图 -->
        <section class="card original-panel" data-testid="original-panel">
          <div class="panel-head">
            <h3>原文证据视图</h3>
            <div class="panel-tools">
              <button class="link" type="button" data-testid="expand-all" @click="expandAll(true)">全部展开</button>
              <button class="link" type="button" data-testid="collapse-all" @click="expandAll(false)">全部收起</button>
            </div>
          </div>
          <p class="hint">
            彩色底纹为各命中的汉字区间；在右侧证据卡片点「切回原文核对」，会按 <code>[start, end)</code>
            字符区间高亮并滚动到原文位置。重叠命中各自保留来源。
          </p>
          <div ref="originalEl" class="original-text" data-testid="original-text">
            <span
              v-for="seg in segments"
              :key="seg.start"
              class="orig-seg"
              :class="segClass(seg)"
              :style="segStyle(seg)"
              :data-seg-start="seg.start"
              :data-seg-end="seg.end"
              :data-hit-ids="seg.covers.map((h) => h.id).join(',')"
            >{{ seg.text }}</span>
          </div>
          <div class="range-legend" data-testid="range-legend">
            <span v-for="h in sheet.hits" :key="h.id" class="legend-chip" :data-testid="`range-chip-${h.id}`">
              <i class="legend-dot" :style="{ background: signalColor(h.signal_type) }"></i>
              {{ h.证据编号 }} · {{ h.信号类型 }} · <code>{{ h.char_range }}</code>
            </span>
          </div>
          <div class="draft-edit" data-testid="draft-edit">
            <details>
              <summary>修改条款草稿原文（签字完成后改草稿，不影响已冻结的签字片段）</summary>
              <textarea v-model="draftText" rows="4" class="draft-textarea" data-testid="draft-text"></textarea>
              <div class="page-actions">
                <button class="btn primary" type="button" data-testid="save-draft" :disabled="busy" @click="saveDraft">
                  保存条款草稿
                </button>
              </div>
            </details>
          </div>
        </section>

        <!-- 右：命中证据列表 + 圈选签字 -->
        <section class="hits-panel">
          <article
            v-for="h in sheet.hits"
            :key="h.id"
            class="card hit-card"
            :class="{ selected: selectedHitId === h.id, active: activeHitId === h.id }"
            :data-testid="`hit-card-${h.id}`"
            :data-selected="selectedHitId === h.id ? 'true' : 'false'"
          >
            <div class="hit-head">
              <label class="select-radio" :title="`圈选 ${h.证据编号}`">
                <input
                  v-model="selectedHitId"
                  type="radio"
                  name="selected-evidence"
                  :value="h.id"
                  :data-testid="`select-hit-${h.id}`"
                />
                <span class="signal-badge" :style="{ background: signalColor(h.signal_type) }">{{ h.信号类型 }}</span>
              </label>
              <strong class="hit-no">{{ h.证据编号 }}</strong>
              <code class="hit-range" :data-testid="`hit-range-${h.id}`">{{ h.char_range }}</code>
              <span class="hit-matched" :data-testid="`hit-matched-${h.id}`">「{{ h.matched_text }}」</span>
              <button
                class="link toggle-btn"
                type="button"
                :data-testid="`hit-expand-${h.id}`"
                :aria-expanded="expanded.has(h.id)"
                @click="toggleExpand(h.id)"
              >
                {{ expanded.has(h.id) ? '收起证据' : '展开证据' }}
              </button>
            </div>
            <div class="hit-source" :data-testid="`hit-source-${h.id}`">
              命中来源：{{ h.rule_source }}
            </div>

            <div v-show="expanded.has(h.id)" class="hit-detail" :data-testid="`hit-detail-${h.id}`">
              <p class="detail-row">
                <span>字符区间：</span><code>[{{ h.start }}, {{ h.end }})</code>
                <button class="link locate-link" type="button" :data-testid="`locate-range-${h.id}`" @click="locateRange(h)">
                  切回原文核对
                </button>
                <span v-if="h.range_valid === false" class="warn-text" :data-testid="`range-invalid-${h.id}`">
                  当前原文在该区间已不一致
                </span>
              </p>

              <div class="detail-block">
                <h4>适用条文</h4>
                <ul class="statute-list" :data-testid="`statutes-${h.id}`">
                  <li v-for="s in h.statutes" :key="s.条文编号">
                    <strong>{{ s.条文编号 }}</strong>
                    <span class="statute-meta">（{{ s.法规名称 }} · {{ s.发布单位 }}）</span>
                    <p>{{ s.条文内容 }}</p>
                  </li>
                </ul>
              </div>

              <div class="detail-block">
                <h4>相关赔偿原句</h4>
                <p class="comp-sentence" :data-testid="`comp-sentence-${h.id}`">{{ h.compensation_sentence || h.sentence || '—' }}</p>
              </div>

              <div class="detail-block">
                <h4>该信号采用的分类规则</h4>
                <p class="class-rule" :data-testid="`classification-${h.id}`">
                  <code>{{ h.classification?.编码 }}</code>
                  {{ h.classification?.名称 }} →
                  <strong>{{ h.classification?.分类结论 }}</strong>（风险等级 {{ h.classification?.风险等级 }}）
                  <span class="class-explain">{{ h.classification?.解释 }}</span>
                </p>
              </div>

              <div v-if="h.overlaps && h.overlaps.length" class="detail-block">
                <h4>重叠区域中的其他来源（分别可查）</h4>
                <ul class="overlap-list" :data-testid="`overlaps-${h.id}`">
                  <li v-for="o in h.overlaps" :key="o.证据编号">
                    {{ o.证据编号 }} · {{ o.信号类型 }} · <code>{{ o.区间 }}</code> · {{ o.规则来源 }}
                  </li>
                </ul>
              </div>

              <div v-if="h.更正记录 && h.更正记录.length" class="detail-block">
                <h4>范围更正记录</h4>
                <ul class="correction-list" :data-testid="`corrections-${h.id}`">
                  <li v-for="(c, i) in h.更正记录" :key="i">
                    {{ c.时间 }} ｜ {{ c.操作人 }} ｜ {{ c.原因 || '无原因' }}：
                    <code>[{{ c.更正前.起始位置 }},{{ c.更正前.结束位置 }})</code>
                    → <code>[{{ c.更正后.起始位置 }},{{ c.更正后.结束位置 }})</code>
                  </li>
                </ul>
              </div>

              <form class="correct-form" :data-testid="`correct-form-${h.id}`" @submit.prevent="submitCorrect(h)">
                <label>
                  新起始
                  <input type="number" v-model.number="correctForms[h.id].start" :data-testid="`correct-start-${h.id}`" />
                </label>
                <label>
                  新结束
                  <input type="number" v-model.number="correctForms[h.id].end" :data-testid="`correct-end-${h.id}`" />
                </label>
                <input
                  v-model="correctForms[h.id].reason"
                  class="correct-reason"
                  :data-testid="`correct-reason-${h.id}`"
                  placeholder="更正原因（如：并发更正另一处免责修饰范围）"
                />
                <button class="btn" type="submit" :data-testid="`submit-correct-${h.id}`">更正范围</button>
              </form>

              <p v-if="h.签字编号" class="signed-tag" :data-testid="`hit-signed-${h.id}`">
                该命中已有签字：{{ h.签字编号 }}
              </p>
            </div>
          </article>

          <div class="card sign-bar" data-testid="sign-bar">
            <template v-if="selectedHit">
              <div class="sign-summary">
                已圈选：<strong>{{ selectedHit.证据编号 }}</strong>
                <span class="signal-badge" :style="{ background: signalColor(selectedHit.signal_type) }">{{ selectedHit.signal_type }}</span>
                「{{ selectedHit.matched_text }}」<code>{{ selectedHit.char_range }}</code>
                <span class="sign-source">来源：{{ selectedHit.rule_source }}</span>
              </div>
              <button class="btn primary" type="button" data-testid="open-sign" :disabled="busy" @click="openSignModal">
                对选中证据签字
              </button>
            </template>
            <p v-else class="hint">请先在上方命中卡片中圈选一条信号（如赔偿信号），再提交签字。</p>
          </div>
        </section>
      </div>

      <!-- 签字证据 / 编号反查 / 风险接收 -->
      <section class="card signature-section" data-testid="signature-section">
        <div class="panel-head">
          <h3>签字证据（按签字编号查到原来的句子与分类规则）</h3>
          <form class="sign-lookup" @submit.prevent="lookupSignature">
            <input v-model="signNoInput" data-testid="sign-no-input" placeholder="输入签字编号，如 SIGN-0001" />
            <button class="btn primary" type="submit" data-testid="sign-lookup">查询签字</button>
          </form>
        </div>

        <div v-if="signatureDetail" class="signature-detail" data-testid="signature-detail">
          <div class="sig-head">
            <strong class="sig-no" data-testid="signature-no">{{ signatureDetail.sign_no }}</strong>
            <span class="status-pill" :class="signatureDetail.status" data-testid="signature-status">{{ signatureDetail.status }}</span>
            <span>签字人：{{ signatureDetail.signer || '—' }}</span>
            <span>{{ signatureDetail.signed_at || '' }}</span>
          </div>
          <dl class="sig-grid">
            <dt>签字依据</dt>
            <dd data-testid="signature-basis">
              {{ signatureDetail.evidence_no }} · {{ signatureDetail.signal_type }} ·
              「{{ signatureDetail.matched_text }}」 <code>{{ signatureDetail.char_range }}</code>
            </dd>
            <dt>命中来源</dt>
            <dd data-testid="signature-rule">{{ signatureDetail.rule_source }}</dd>
            <dt>分类规则</dt>
            <dd data-testid="signature-classification">
              <code>{{ signatureDetail.classification?.编码 }}</code>
              {{ signatureDetail.classification?.名称 }} →
              <strong>{{ signatureDetail.classification?.分类结论 }}</strong>
              （风险 {{ signatureDetail.classification?.风险等级 }}）
            </dd>
            <dt>赔偿原句（签字时冻结）</dt>
            <dd class="sig-sentence" data-testid="signature-sentence">{{ signatureDetail.sentence }}</dd>
            <dt>当时原文片段</dt>
            <dd><pre class="sig-original" data-testid="signature-original-text">{{ signatureDetail.original_text }}</pre></dd>
            <dt>适用条文</dt>
            <dd>
              <ul class="statute-list">
                <li v-for="s in signatureDetail.statutes" :key="s.条文编号">
                  <strong>{{ s.条文编号 }}</strong>：{{ s.条文内容 }}
                </li>
              </ul>
            </dd>
            <dt>签字意见</dt>
            <dd>{{ signatureDetail.opinion }}</dd>
          </dl>
          <div class="sig-actions">
            <input v-model="returnReason" data-testid="return-reason" placeholder="退回原因（可选）" />
            <button class="btn" type="button" :data-testid="`return-signature-${signatureDetail.id}`" :disabled="busy" @click="actSignature('退回')">
              退回签字
            </button>
            <button class="btn primary" type="button" :data-testid="`reverify-signature-${signatureDetail.id}`" :disabled="busy" @click="actSignature('重新核验')">
              重新核验同一处
            </button>
          </div>

          <div class="receive-box" data-testid="receive-box">
            <h4>风险评估接收结论：用证据单定位原文与命中来源，核验所签解释是否仍可采用</h4>
            <div class="receive-row">
              <input
                v-model="receiveRiskKey"
                data-testid="receive-risk-key"
                :placeholder="sheet.risk?.评估编号 || '风险评估编号或 id'"
              />
              <button class="btn primary" type="button" data-testid="receive-conclusion" :disabled="busy" @click="receiveConclusion">
                接收并核验
              </button>
            </div>
            <div v-if="receiveResult" class="receive-result" data-testid="receive-result">
              <p class="verdict" :class="receiveResult.assessment.applicable ? 'ok' : 'bad'" data-testid="receive-verdict">
                {{ receiveResult.assessment.applicable ? '✓ 所签解释仍可采用' : '✗ 所签解释需重新核验' }}
                <span v-if="receiveResult.replayed" class="replay-tag">（重复接收，只登记一次）</span>
              </p>
              <ul class="reason-list" data-testid="receive-reasons">
                <li v-for="(reason, i) in receiveResult.assessment.reasons" :key="i">{{ reason }}</li>
              </ul>
              <p class="locate-line" data-testid="receive-locate">
                定位：{{ receiveResult.receipt.定位.条款编号 }} ／ {{ receiveResult.receipt.定位.命中来源 }} ／
                {{ receiveResult.receipt.定位.字符区间 }}
              </p>
            </div>
          </div>
        </div>
        <p v-else class="hint" data-testid="signature-empty">
          签字完成后会自动展示签字证据；也可在上方输入签字编号反查。被退回的签字可在此就同一处命中继续核验。
        </p>

        <div v-if="sheet.signatures.length" class="sig-list" data-testid="sheet-signature-list">
          <h4>本证据单签字记录</h4>
          <div class="table-scroll">
            <table class="data-table compact-table">
              <thead>
                <tr><th>签字编号</th><th>依据证据</th><th>信号</th><th>状态</th><th>签字人</th><th>时间</th><th></th></tr>
              </thead>
              <tbody>
                <tr v-for="s in sheet.signatures" :key="s.id" :data-testid="`sheet-sig-${s.id}`">
                  <td>{{ s.sign_no }}</td>
                  <td>{{ s.evidence_no }}</td>
                  <td>{{ s.signal_type }}</td>
                  <td><span class="status-pill" :class="s.status">{{ s.status }}</span></td>
                  <td>{{ s.signer }}</td>
                  <td>{{ s.signed_at }}</td>
                  <td><button class="link" type="button" :data-testid="`view-sig-${s.id}`" @click="loadSignature(s.sign_no)">查看</button></td>
                </tr>
              </tbody>
            </table>
          </div>
        </div>
      </section>
    </template>

    <!-- 新增候选证据弹窗 -->
    <div v-if="showCandidate" class="modal-backdrop" data-testid="candidate-modal">
      <form class="modal evidence-modal" @submit.prevent="submitCandidate">
        <h3>新增候选证据</h3>
        <label class="create-field">
          <span>信号类型</span>
          <select v-model="candidateForm.signal_type" data-testid="candidate-type">
            <option value="候选证据">候选证据（整句 / 人工）</option>
            <option value="赔偿信号">赔偿信号</option>
            <option value="无条件信号">无条件信号</option>
            <option value="免责修饰">免责修饰</option>
            <option value="其他信号">其他信号</option>
          </select>
        </label>
        <div class="span-row">
          <label class="create-field">
            <span>起始位置（含）</span>
            <input type="number" v-model.number="candidateForm.start" data-testid="candidate-start" />
          </label>
          <label class="create-field">
            <span>结束位置（不含）</span>
            <input type="number" v-model.number="candidateForm.end" data-testid="candidate-end" />
          </label>
          <button class="btn whole-btn" type="button" data-testid="candidate-whole" @click="fillWholeRange">
            覆盖整句 [0, {{ sheet?.text_length ?? 0 }})
          </button>
        </div>
        <label class="create-field">
          <span>命中文字（留空则按区间从原文切取）</span>
          <input v-model="candidateForm.matched_text" data-testid="candidate-text" placeholder="例如：无条件赔偿" />
        </label>
        <label class="create-field">
          <span>规则来源说明</span>
          <input v-model="candidateForm.source_note" data-testid="candidate-source" placeholder="例如：整句覆盖候选规则" />
        </label>
        <div class="page-actions">
          <button class="btn" type="button" @click="showCandidate = false">取消</button>
          <button class="btn primary" type="submit" data-testid="submit-candidate" :disabled="busy">
            {{ busy ? '提交中…' : '加入证据单' }}
          </button>
        </div>
      </form>
    </div>

    <!-- 签字弹窗 -->
    <div v-if="showSign" class="modal-backdrop" data-testid="sign-modal">
      <form class="modal evidence-modal" @submit.prevent="submitSign">
        <h3>对圈选证据签字</h3>
        <div v-if="selectedHit" class="sign-modal-basis">
          <p><strong>{{ selectedHit.证据编号 }}</strong> · {{ selectedHit.signal_type }} · 「{{ selectedHit.matched_text }}」 <code>{{ selectedHit.char_range }}</code></p>
          <p>规则来源：{{ selectedHit.rule_source }}</p>
          <p>分类规则：{{ selectedHit.classification?.编码 }} {{ selectedHit.classification?.名称 }} → {{ selectedHit.classification?.分类结论 }}</p>
        </div>
        <label class="create-field">
          <span>签字人</span>
          <input v-model="signForm.signer" data-testid="signer" />
        </label>
        <label class="create-field">
          <span>签字意见</span>
          <textarea v-model="signForm.opinion" rows="3" data-testid="sign-opinion"></textarea>
        </label>
        <p class="hint">
          签字会冻结该命中在签字时点的原句、字符区间与分类规则；之后修改条款草稿或更正其他位置，
          都不会把别的出处写成这条签字的依据。
        </p>
        <div class="page-actions">
          <button class="btn" type="button" @click="showSign = false">取消</button>
          <button class="btn primary" type="submit" data-testid="submit-sign" :disabled="busy">
            {{ busy ? '提交中…' : '确认签字' }}
          </button>
        </div>
      </form>
    </div>
  </section>
</template>

<script setup lang="ts">
import { computed, nextTick, onMounted, reactive, ref } from 'vue'
import { useRoute } from 'vue-router'

import {
  addEvidenceHit,
  correctEvidenceHit,
  fetchEvidenceSheet,
  fetchSignature,
  receiveRiskConclusion,
  signEvidence,
  signatureAction,
  updateModuleEntry,
  type EvidenceHit,
  type EvidenceSheet,
  type ReceiveResult,
  type SignatureRecord,
  type SheetLocator,
} from '@/api/evidence'

const route = useRoute()

// 当前证据单的定位条件；操作后刷新沿用同一入口（复核/风险/条款），不丢上下文。
const activeLocator = ref<SheetLocator>({})

const sheet = ref<EvidenceSheet | null>(null)
const loading = ref(false)
const loadError = ref('')
const busy = ref(false)
const notice = ref<{ kind: 'ok' | 'error'; text: string } | null>(null)
let noticeTimer: number | undefined

const locateKey = ref('')
const locateType = ref('auto')
const expanded = ref<Set<number>>(new Set())
const selectedHitId = ref<number | null>(null)
const activeHitId = ref<number | null>(null)
const flashStart = ref<number | null>(null)
const originalEl = ref<HTMLElement | null>(null)

const correctForms = reactive<Record<number, { start: number | undefined; end: number | undefined; reason: string }>>({})

const showCandidate = ref(false)
const candidateForm = reactive({
  signal_type: '候选证据',
  start: 0,
  end: 0,
  matched_text: '',
  source_note: '',
})

const showSign = ref(false)
const signForm = reactive({ signer: '复核人', opinion: '同意按所选命中信号的分类规则出具复核结论' })

const signNoInput = ref('')
const signatureDetail = ref<SignatureRecord | null>(null)
const returnReason = ref('')
const receiveRiskKey = ref('')
const receiveResult = ref<ReceiveResult | null>(null)
const draftText = ref('')

function errorMessage(error: unknown): string {
  return error instanceof Error ? error.message : '操作失败'
}

function notify(kind: 'ok' | 'error', text: string) {
  notice.value = { kind, text }
  if (noticeTimer) window.clearTimeout(noticeTimer)
  noticeTimer = window.setTimeout(() => {
    notice.value = null
  }, 7000)
}

function locatorFromRoute(): SheetLocator {
  const q = route.query
  const loc: SheetLocator = {}
  if (q.clause_id) loc.clause_id = String(q.clause_id)
  if (q.clause_no) loc.clause_no = String(q.clause_no)
  if (q.risk_id) loc.risk_id = String(q.risk_id)
  if (q.risk_no) loc.risk_no = String(q.risk_no)
  if (q.review_id) loc.review_id = String(q.review_id)
  if (q.review_no) loc.review_no = String(q.review_no)
  return loc
}

async function loadSheet(locator?: SheetLocator, options: { keepSelection?: boolean } = {}) {
  loading.value = true
  loadError.value = ''
  try {
    const loc = locator ?? activeLocator.value ?? locatorFromRoute()
    activeLocator.value = loc
    const data = await fetchEvidenceSheet(loc)
    sheet.value = data
    draftText.value = data.clause?.条款内容 ?? data.original_text ?? ''
    for (const hit of data.hits) {
      if (!correctForms[hit.id]) {
        correctForms[hit.id] = { start: hit.start, end: hit.end, reason: '' }
      }
    }
    if (!options.keepSelection && selectedHitId.value === null) {
      const compensation = data.hits.find((h) => h.signal_type === '赔偿信号')
      if (compensation) selectedHitId.value = compensation.id
    }
    if (!receiveRiskKey.value && data.risk?.评估编号) {
      receiveRiskKey.value = data.risk.评估编号
    }
    return data
  } catch (error) {
    loadError.value = errorMessage(error)
    return null
  } finally {
    loading.value = false
  }
}

function reloadCurrent() {
  void loadSheet()
}

async function locateByKey() {
  const key = locateKey.value.trim()
  if (!key) {
    await loadSheet()
    return
  }
  if (locateType.value === 'sign' || key.startsWith('SIGN-')) {
    await loadSignature(key)
    return
  }
  const loc: SheetLocator = {}
  if (locateType.value === 'clause' || key.startsWith('CLAU')) {
    loc.clause_no = key
  } else if (locateType.value === 'risk' || key.startsWith('RISK') || key.startsWith('RS-')) {
    loc.risk_no = key
  } else if (locateType.value === 'review' || key.startsWith('REVI')) {
    loc.review_no = key
  } else if (/^\d+$/.test(key)) {
    loc.clause_id = key
  } else {
    loc.clause_no = key
  }
  selectedHitId.value = null
  await loadSheet(loc)
}

// ---------------------------------------------------------------------------
// 原文分段高亮（边界取全部命中区间端点，重叠也能逐段着色）
// ---------------------------------------------------------------------------

interface TextSegment {
  start: number
  end: number
  text: string
  covers: EvidenceHit[]
}

const segments = computed<TextSegment[]>(() => {
  const text = sheet.value?.original_text ?? ''
  if (!text) return []
  const bounds = new Set<number>([0, text.length])
  for (const hit of sheet.value?.hits ?? []) {
    bounds.add(Math.max(0, Math.min(text.length, hit.start)))
    bounds.add(Math.max(0, Math.min(text.length, hit.end)))
  }
  const points = [...bounds].filter((n) => n >= 0 && n <= text.length).sort((a, b) => a - b)
  const result: TextSegment[] = []
  for (let i = 0; i < points.length - 1; i += 1) {
    const start = points[i]
    const end = points[i + 1]
    if (end <= start) continue
    const covers = (sheet.value?.hits ?? []).filter((h) => h.start <= start && end <= h.end)
    result.push({ start, end, text: text.slice(start, end), covers })
  }
  return result
})

function signalColor(signalType?: string): string {
  const type = signalType ?? ''
  if (type.includes('赔偿')) return '#dc2626'
  if (type.includes('无条件')) return '#2563eb'
  if (type.includes('免责')) return '#b45309'
  if (type.includes('候选')) return '#7c3aed'
  return '#0f766e'
}

function hexAlpha(hex: string, alpha: number): string {
  const normalized = hex.replace('#', '')
  const r = parseInt(normalized.slice(0, 2), 16)
  const g = parseInt(normalized.slice(2, 4), 16)
  const b = parseInt(normalized.slice(4, 6), 16)
  return `rgba(${r}, ${g}, ${b}, ${alpha})`
}

function segClass(seg: TextSegment): Record<string, boolean> {
  const active = activeHitId.value !== null && seg.covers.some((h) => h.id === activeHitId.value)
  return {
    'seg-hit': seg.covers.length > 0,
    'seg-active': active,
    'seg-flash': flashStart.value === seg.start,
  }
}

function segStyle(seg: TextSegment): Record<string, string> {
  const activeHit = sheet.value?.hits.find((h) => h.id === activeHitId.value)
  if (activeHit && seg.covers.some((h) => h.id === activeHit.id)) {
    const color = signalColor(activeHit.signal_type)
    return { background: hexAlpha(color, 0.28), boxShadow: `inset 0 -3px 0 ${color}` }
  }
  if (seg.covers.length > 0) {
    const color = signalColor(seg.covers[0].signal_type)
    return { background: hexAlpha(color, 0.1), boxShadow: `inset 0 -2px 0 ${hexAlpha(color, 0.55)}` }
  }
  return {}
}

function toggleExpand(id: number) {
  const next = new Set(expanded.value)
  if (next.has(id)) next.delete(id)
  else next.add(id)
  expanded.value = next
}

function expandAll(value: boolean) {
  expanded.value = value ? new Set((sheet.value?.hits ?? []).map((h) => h.id)) : new Set()
}

async function locateRange(hit: EvidenceHit) {
  activeHitId.value = hit.id
  expanded.value = new Set([...expanded.value, hit.id])
  flashStart.value = hit.start
  await nextTick()
  const node = originalEl.value?.querySelector<HTMLElement>(`[data-seg-start="${hit.start}"]`)
  node?.scrollIntoView({ behavior: 'smooth', block: 'center' })
  window.setTimeout(() => {
    if (flashStart.value === hit.start) flashStart.value = null
  }, 1800)
}

const selectedHit = computed<EvidenceHit | null>(
  () => sheet.value?.hits.find((h) => h.id === selectedHitId.value) ?? null,
)

// ---------------------------------------------------------------------------
// 候选证据
// ---------------------------------------------------------------------------

function openCandidate() {
  if (!sheet.value) return
  candidateForm.signal_type = '候选证据'
  candidateForm.start = 0
  candidateForm.end = sheet.value.text_length
  candidateForm.matched_text = ''
  candidateForm.source_note = ''
  showCandidate.value = true
}

function fillWholeRange() {
  candidateForm.start = 0
  candidateForm.end = sheet.value?.text_length ?? 0
}

async function submitCandidate() {
  if (!sheet.value) return
  busy.value = true
  try {
    const whole = Number(candidateForm.start) === 0 && Number(candidateForm.end) === sheet.value.text_length
    const body: Record<string, unknown> = {
      clause_id: sheet.value.clause.id,
      signal_type: candidateForm.signal_type,
      matched_text: candidateForm.matched_text || undefined,
      source_note: candidateForm.source_note || undefined,
    }
    if (whole) {
      body.whole_sentence = true
    } else {
      body.start = Number(candidateForm.start)
      body.end = Number(candidateForm.end)
    }
    const result = await addEvidenceHit(body)
    notify('ok', result.message)
    showCandidate.value = false
    const createdId = result.hit.id
    await loadSheet(undefined, { keepSelection: true })
    expanded.value = new Set([...expanded.value, createdId])
  } catch (error) {
    notify('error', errorMessage(error))
  } finally {
    busy.value = false
  }
}

async function addWholeCandidate() {
  if (!sheet.value) return
  busy.value = true
  try {
    const result = await addEvidenceHit({
      clause_id: sheet.value.clause.id,
      signal_type: '候选证据',
      whole_sentence: true,
    })
    notify('ok', result.message)
    await loadSheet(undefined, { keepSelection: true })
    expanded.value = new Set([...expanded.value, result.hit.id])
  } catch (error) {
    notify('error', errorMessage(error))
  } finally {
    busy.value = false
  }
}

// ---------------------------------------------------------------------------
// 范围更正（只影响被指定的命中）
// ---------------------------------------------------------------------------

async function submitCorrect(hit: EvidenceHit) {
  const form = correctForms[hit.id]
  if (!form || form.start === undefined || form.end === undefined) {
    notify('error', '请填写更正后的起始位置与结束位置')
    return
  }
  busy.value = true
  try {
    const result = await correctEvidenceHit(hit.证据编号, {
      start: Number(form.start),
      end: Number(form.end),
      reason: form.reason || '范围更正',
    })
    notify('ok', result.message)
    await loadSheet(undefined, { keepSelection: true })
  } catch (error) {
    notify('error', errorMessage(error))
  } finally {
    busy.value = false
  }
}

// ---------------------------------------------------------------------------
// 签字
// ---------------------------------------------------------------------------

function openSignModal() {
  if (!selectedHit.value) {
    notify('error', '请先圈选一条命中证据')
    return
  }
  signForm.signer = sheet.value?.review?.负责人 || '复核人'
  showSign.value = true
}

async function submitSign() {
  const hit = selectedHit.value
  if (!hit || !sheet.value) return
  busy.value = true
  try {
    const body: Record<string, unknown> = {
      evidence_id: hit.id,
      signer: signForm.signer,
      opinion: signForm.opinion,
    }
    if (sheet.value.review?.id) body.review_id = sheet.value.review.id
    if (sheet.value.risk?.id) body.risk_id = sheet.value.risk.id
    const result = await signEvidence(body)
    notify('ok', result.message)
    showSign.value = false
    signatureDetail.value = result.signature
    signNoInput.value = result.signature.sign_no
    receiveResult.value = null
    if (!receiveRiskKey.value && result.signature.risk_no) {
      receiveRiskKey.value = String(result.signature.risk_no)
    }
    await loadSheet(undefined, { keepSelection: true })
  } catch (error) {
    notify('error', errorMessage(error))
  } finally {
    busy.value = false
  }
}

async function loadSignature(key: string) {
  const trimmed = key.trim()
  if (!trimmed) return
  busy.value = true
  try {
    const result = await fetchSignature(trimmed)
    signatureDetail.value = result.signature
    signNoInput.value = result.signature.sign_no
    receiveResult.value = null
    if (!receiveRiskKey.value && result.signature.risk_no) {
      receiveRiskKey.value = String(result.signature.risk_no)
    }
  } catch (error) {
    notify('error', errorMessage(error))
  } finally {
    busy.value = false
  }
}

function lookupSignature() {
  void loadSignature(signNoInput.value)
}

async function actSignature(action: '退回' | '重新核验') {
  if (!signatureDetail.value) return
  busy.value = true
  try {
    const result = await signatureAction(signatureDetail.value.sign_no, action, returnReason.value || undefined)
    signatureDetail.value = result.signature
    notify('ok', result.message)
    if (sheet.value) await loadSheet(undefined, { keepSelection: true })
  } catch (error) {
    notify('error', errorMessage(error))
  } finally {
    busy.value = false
  }
}

// ---------------------------------------------------------------------------
// 风险评估接收结论
// ---------------------------------------------------------------------------

async function receiveConclusion() {
  if (!sheet.value) return
  const riskKey = receiveRiskKey.value.trim() || sheet.value.risk?.评估编号 || ''
  const signNo = signatureDetail.value?.sign_no || signNoInput.value.trim()
  if (!riskKey) {
    notify('error', '请填写风险评估编号或 id')
    return
  }
  if (!signNo) {
    notify('error', '请先查询或提交一条签字，取得签字编号')
    return
  }
  busy.value = true
  try {
    const result = await receiveRiskConclusion(riskKey, { sign_no: signNo })
    receiveResult.value = result
    notify('ok', result.message)
    await loadSheet(undefined, { keepSelection: true })
  } catch (error) {
    notify('error', errorMessage(error))
  } finally {
    busy.value = false
  }
}

// ---------------------------------------------------------------------------
// 条款草稿编辑
// ---------------------------------------------------------------------------

async function saveDraft() {
  if (!sheet.value) return
  busy.value = true
  try {
    const result = await updateModuleEntry('clause', sheet.value.clause.id, { 条款内容: draftText.value })
    notify(result.ok ? 'ok' : 'error', result.message)
    await loadSheet(undefined, { keepSelection: true })
  } catch (error) {
    notify('error', errorMessage(error))
  } finally {
    busy.value = false
  }
}

onMounted(async () => {
  activeLocator.value = locatorFromRoute()
  const signNo = route.query.sign_no
  if (typeof signNo === 'string' && signNo) {
    signNoInput.value = signNo
    await loadSignature(signNo)
  }
  await loadSheet()
})
</script>

<style scoped>
.evidence-page { display: flex; flex-direction: column; gap: 14px; }
.locate-bar {
  display: flex; flex-wrap: wrap; gap: 10px; align-items: flex-end;
  background: #fff; border: 1px solid var(--border, #cfdbd5); border-radius: 10px; padding: 14px;
}
.locate-type { display: flex; flex-direction: column; gap: 4px; font-size: 12px; color: var(--muted, #50665e); }
.locate-type select, .locate-input, .sign-lookup input, .receive-row input, .sig-actions input,
.correct-reason, .draft-textarea, .modal input, .modal select, .modal textarea {
  border: 1px solid #9eafa4; border-radius: 6px; padding: 8px 10px; font: inherit; font-size: 13px;
}
.locate-input { flex: 1; min-width: 240px; }
.notice { margin: 0; padding: 10px 14px; border-radius: 8px; font-size: 13px; }
.notice.ok { background: #e7f4ec; color: #166534; border: 1px solid #b7dfc4; }
.notice.error { background: #fdeceb; color: #b42318; border: 1px solid #f3c2bd; }
.hint { font-size: 12.5px; color: var(--muted, #50665e); margin: 4px 0; line-height: 1.7; }
.error-box { display: flex; gap: 12px; align-items: center; background: #fdeceb; border: 1px solid #f3c2bd; border-radius: 8px; padding: 12px 14px; }

.context-row { display: grid; grid-template-columns: repeat(auto-fit, minmax(210px, 1fr)); gap: 12px; }
.context-card {
  background: #fff; border: 1px solid var(--border, #cfdbd5); border-radius: 10px; padding: 12px 14px;
  display: flex; flex-direction: column; gap: 4px; font-size: 12.5px; color: var(--muted, #50665e);
}
.context-card strong { font-size: 16px; color: #192e27; }
.ctx-label { font-size: 12px; text-transform: none; }
.ctx-line { overflow: hidden; text-overflow: ellipsis; display: -webkit-box; -webkit-line-clamp: 2; -webkit-box-orient: vertical; }

.evidence-grid { display: grid; grid-template-columns: minmax(0, 1.15fr) minmax(0, 1fr); gap: 14px; align-items: start; }
.card { background: #fff; border: 1px solid var(--border, #cfdbd5); border-radius: 12px; padding: 16px; }
.panel-head { display: flex; align-items: center; justify-content: space-between; gap: 12px; flex-wrap: wrap; margin-bottom: 8px; }
.panel-head h3 { margin: 0; font-size: 17px; color: #192e27; }
.panel-tools { display: flex; gap: 12px; }

.original-text {
  border: 1px solid #d8e2dc; border-radius: 8px; background: #fbfdfc;
  padding: 14px 16px; font-size: 15px; line-height: 2.1; white-space: pre-wrap; word-break: break-all;
  max-height: 420px; overflow-y: auto;
}
.orig-seg { border-radius: 3px; padding: 0 1px; transition: background 0.15s; }
.orig-seg.seg-active { outline: 2px solid rgba(23, 60, 50, 0.55); outline-offset: 1px; }
.orig-seg.seg-flash { animation: seg-flash 1.8s ease; }
@keyframes seg-flash {
  0%, 100% { filter: brightness(1); }
  20%, 60% { filter: brightness(1.35); }
}
.range-legend { display: flex; flex-wrap: wrap; gap: 8px; margin-top: 10px; }
.legend-chip {
  display: inline-flex; align-items: center; gap: 6px; font-size: 12px; color: #344e40;
  background: #f1f5f2; border: 1px solid var(--border, #cfdbd5); border-radius: 999px; padding: 4px 10px;
}
.legend-dot { width: 10px; height: 10px; border-radius: 50%; display: inline-block; }
.legend-chip code, .hit-range, .sign-summary code, .sig-grid code, .correct-form code {
  font-family: 'IBM Plex Mono', ui-monospace, monospace; font-size: 11.5px; background: #eef2ef; padding: 1px 5px; border-radius: 4px;
}
.draft-edit { margin-top: 12px; border-top: 1px dashed var(--border, #cfdbd5); padding-top: 10px; }
.draft-edit summary { cursor: pointer; font-size: 13px; color: #344e40; font-weight: 600; }
.draft-textarea { width: 100%; margin-top: 8px; resize: vertical; }

.hits-panel { display: flex; flex-direction: column; gap: 12px; }
.hit-card { padding: 14px 16px; transition: border-color 0.15s, box-shadow 0.15s; }
.hit-card.selected { border-color: #175849; box-shadow: 0 0 0 2px rgba(23, 88, 73, 0.18); }
.hit-card.active { border-color: #ab6e29; }
.hit-head { display: flex; align-items: center; gap: 10px; flex-wrap: wrap; }
.select-radio { display: inline-flex; align-items: center; gap: 8px; cursor: pointer; }
.select-radio input { width: 16px; height: 16px; accent-color: #175849; }
.signal-badge { color: #fff; font-size: 12px; border-radius: 999px; padding: 3px 10px; white-space: nowrap; }
.hit-no { font-size: 14px; color: #192e27; }
.hit-range { color: #175849; }
.hit-matched { font-size: 14px; font-weight: 600; color: #b42318; }
.toggle-btn { margin-left: auto; font-weight: 600; }
.hit-source { margin-top: 8px; font-size: 12.5px; color: var(--muted, #50665e); }
.hit-detail { margin-top: 10px; border-top: 1px dashed var(--border, #cfdbd5); padding-top: 10px; display: flex; flex-direction: column; gap: 10px; }
.detail-row { margin: 0; font-size: 13px; display: flex; align-items: center; gap: 8px; flex-wrap: wrap; }
.locate-link { font-weight: 600; }
.warn-text { color: #b42318; font-size: 12px; font-weight: 600; }
.detail-block h4 { margin: 0 0 6px; font-size: 13px; color: #344e40; }
.statute-list, .overlap-list, .correction-list { margin: 0; padding-left: 18px; font-size: 12.5px; line-height: 1.7; color: #33473f; }
.statute-list li p { margin: 2px 0 6px; color: #50665e; }
.statute-meta { color: var(--muted, #50665e); font-size: 12px; }
.comp-sentence {
  margin: 0; background: #fbf6ec; border-left: 3px solid #ab6e29; border-radius: 0 6px 6px 0;
  padding: 8px 12px; font-size: 13.5px; line-height: 1.8; color: #4a3517;
}
.class-rule { margin: 0; font-size: 12.5px; line-height: 1.8; color: #33473f; }
.class-explain { display: block; color: var(--muted, #50665e); }
.correct-form { display: flex; flex-wrap: wrap; gap: 8px; align-items: flex-end; background: #f6f9f7; border-radius: 8px; padding: 10px; }
.correct-form label { display: flex; flex-direction: column; gap: 3px; font-size: 12px; color: var(--muted, #50665e); }
.correct-form label input { width: 86px; }
.correct-reason { flex: 1; min-width: 160px; }
.signed-tag { margin: 0; font-size: 12.5px; color: #166534; font-weight: 600; }

.sign-bar { display: flex; align-items: center; justify-content: space-between; gap: 12px; flex-wrap: wrap; border-color: #175849; background: #f3f8f5; }
.sign-summary { font-size: 13px; display: flex; align-items: center; gap: 8px; flex-wrap: wrap; color: #192e27; }
.sign-source { color: var(--muted, #50665e); font-size: 12px; flex-basis: 100%; }

.signature-section { display: flex; flex-direction: column; gap: 12px; }
.sign-lookup { display: flex; gap: 8px; }
.sign-lookup input { width: 260px; }
.signature-detail { border: 1px solid #d8e2dc; border-radius: 10px; padding: 14px; background: #fbfdfc; }
.sig-head { display: flex; align-items: center; gap: 12px; flex-wrap: wrap; margin-bottom: 10px; font-size: 13px; color: var(--muted, #50665e); }
.sig-no { font-size: 17px; color: #175849; font-family: 'IBM Plex Mono', monospace; }
.status-pill { display: inline-block; border-radius: 999px; padding: 2px 10px; font-size: 12px; font-weight: 600; }
.status-pill.有效 { background: #dcf0e4; color: #166534; }
.status-pill.已退回 { background: #fde2e0; color: #b42318; }
.sig-grid { display: grid; grid-template-columns: 110px minmax(0, 1fr); gap: 8px 14px; margin: 0; font-size: 13px; line-height: 1.7; }
.sig-grid dt { color: var(--muted, #50665e); }
.sig-grid dd { margin: 0; min-width: 0; }
.sig-sentence { background: #fbf6ec; border-left: 3px solid #ab6e29; padding: 8px 12px; border-radius: 0 6px 6px 0; }
.sig-original { white-space: pre-wrap; word-break: break-all; background: #f1f5f2; border-radius: 6px; padding: 10px; margin: 0; font-size: 12.5px; line-height: 1.8; max-height: 220px; overflow: auto; }
.sig-actions { display: flex; gap: 8px; align-items: center; flex-wrap: wrap; margin-top: 12px; }
.sig-actions input { flex: 1; min-width: 200px; }
.receive-box { margin-top: 14px; border-top: 1px dashed var(--border, #cfdbd5); padding-top: 12px; }
.receive-box h4 { margin: 0 0 8px; font-size: 14px; color: #344e40; }
.receive-row { display: flex; gap: 8px; flex-wrap: wrap; }
.receive-row input { flex: 1; min-width: 220px; }
.receive-result { margin-top: 10px; border-radius: 8px; padding: 10px 12px; background: #f6f9f7; border: 1px solid var(--border, #cfdbd5); }
.verdict { margin: 0 0 6px; font-weight: 700; font-size: 14px; }
.verdict.ok { color: #166534; }
.verdict.bad { color: #b42318; }
.replay-tag { font-weight: 400; font-size: 12px; color: var(--muted, #50665e); }
.reason-list { margin: 0; padding-left: 18px; font-size: 12.5px; line-height: 1.8; color: #33473f; }
.locate-line { margin: 8px 0 0; font-size: 12px; color: var(--muted, #50665e); font-family: 'IBM Plex Mono', monospace; }
.sig-list h4 { margin: 0 0 8px; font-size: 14px; color: #344e40; }
.compact-table th, .compact-table td { font-size: 12.5px; padding: 8px 10px; }

.modal { width: min(620px, 100%); }
.evidence-modal .span-row { display: flex; gap: 10px; align-items: flex-end; flex-wrap: wrap; }
.span-row .create-field { flex: 1; min-width: 120px; }
.whole-btn { min-height: 40px; white-space: nowrap; }
.sign-modal-basis { background: #f3f8f5; border: 1px solid var(--border, #cfdbd5); border-radius: 8px; padding: 10px 12px; font-size: 13px; line-height: 1.8; margin-bottom: 12px; }
.sign-modal-basis p { margin: 0; }

@media (max-width: 1100px) {
  .evidence-grid { grid-template-columns: 1fr; }
}
@media (max-width: 720px) {
  .sig-grid { grid-template-columns: 1fr; }
  .sig-grid dt { margin-top: 6px; }
  .toggle-btn { margin-left: 0; }
}
</style>
