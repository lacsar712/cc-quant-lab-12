import { api } from "../api.js";
import { fmtNum } from "../chart.js";

export const PnlPanel = {
  name: "PnlPanel",
  data() {
    return { rows: [], settling: false, detail: null, error: "" };
  },
  async mounted() {
    await this.load();
  },
  template: `
  <section>
    <h2>盈亏日结</h2>
    <div class="sim-bar">
      <button :disabled="settling" @click="settle">生成当日日结（同事务结转）</button>
      <span v-if="halfCount" class="alert-warn">存在 {{ halfCount }} 条半结转事故票（已沉归档，不计入全日结）</span>
    </div>
    <p v-if="error" class="alert-warn">{{ error }}</p>
    <table class="data-table" style="margin-top:0.75rem">
      <thead>
        <tr><th>交易日</th><th>结转状态</th><th>实现盈亏</th><th>浮动盈亏</th><th>手续费</th><th>净盈亏</th><th>收盘权益</th><th>结转票号</th></tr>
      </thead>
      <tbody>
        <tr v-for="r in rows" :key="r.id"
            :class="{ 'row-half': r.结转状态==='半结转' }"
            @click="openDetail(r.交易日)" style="cursor:pointer">
          <td>{{ r.交易日 }}</td>
          <td>
            <span :class="r.结转状态==='半结转' ? 'badge-half' : 'badge-full'">{{ r.状态文案 || r.结转状态 }}</span>
          </td>
          <td class="num">{{ fmt(r.实现盈亏) }}</td>
          <td class="num">{{ fmt(r.浮动盈亏) }}</td>
          <td class="num">{{ fmt(r.手续费合计) }}</td>
          <td class="num">{{ fmt(r.净盈亏) }}</td>
          <td class="num">{{ fmt(r.收盘权益) }}</td>
          <td class="num">{{ r.结转票号 || '—' }}</td>
        </tr>
      </tbody>
    </table>

    <div v-if="detail" class="detail-box" style="margin-top:1rem">
      <h3>日结详情 · {{ detail.交易日 }}
        <span :class="detail.结转状态==='半结转' ? 'badge-half' : 'badge-full'">{{ detail.状态文案 || detail.结转状态 }}</span>
        <button @click="detail=null" style="margin-left:0.5rem">关闭</button>
      </h3>
      <p>结转票号：<span class="num">{{ detail.结转票号 || '—' }}</span></p>
      <p v-if="detail.凭证 && detail.凭证.失败原因" class="alert-warn">事故原因：{{ detail.凭证.失败原因 }}</p>
      <h4>同票仓位快照</h4>
      <table class="data-table">
        <thead><tr><th>品种</th><th>方向</th><th>手数</th><th>开仓价</th><th>结平价</th><th>实现盈亏</th><th>手续费</th></tr></thead>
        <tbody>
          <tr v-for="(s,i) in (detail.仓位快照||[])" :key="i">
            <td class="num">{{ s.品种_id }}</td>
            <td>{{ s.方向 }}</td>
            <td class="num">{{ s.手数 }}</td>
            <td class="num">{{ fmt(s.开仓价) }}</td>
            <td class="num">{{ fmt(s.结平价) }}</td>
            <td class="num">{{ fmt(s.实现盈亏) }}</td>
            <td class="num">{{ fmt(s.手续费) }}</td>
          </tr>
          <tr v-if="!(detail.仓位快照||[]).length">
            <td colspan="7" :class="detail.结转状态==='半结转' ? 'alert-warn' : ''">
              {{ detail.结转状态==='半结转' ? '半结转：无同票仓位快照，账仓分叉' : '当日无持仓结转' }}
            </td>
          </tr>
        </tbody>
      </table>
    </div>
  </section>
  `,
  computed: {
    halfCount() {
      return this.rows.filter((r) => r.结转状态 === "半结转").length;
    },
  },
  methods: {
    fmt: fmtNum,
    async load() {
      const data = await api.pnlDaily();
      this.rows = data.items || [];
    },
    async openDetail(day) {
      try {
        this.detail = await api.pnlDetail(day);
      } catch (e) {
        this.error = e.message;
      }
    },
    async settle() {
      this.settling = true;
      this.error = "";
      try {
        await api.pnlSettle();
        await this.load();
      } catch (e) {
        this.error = e.message;
      } finally {
        this.settling = false;
      }
    },
  },
};
