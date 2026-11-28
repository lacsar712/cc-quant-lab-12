import { api } from "../api.js";
import { fmtNum } from "../chart.js";

export const SimbookPanel = {
  name: "SimbookPanel",
  data() {
    return { positions: [], trades: [], carries: [] };
  },
  async mounted() {
    await this.refresh();
  },
  template: `
  <section>
    <h2>仿真簿</h2>
    <button @click="refresh">刷新</button>
    <h3>持仓</h3>
    <table class="data-table">
      <thead><tr><th>品种</th><th>方向</th><th>手数</th><th>开仓价</th><th>浮盈</th><th>结转</th></tr></thead>
      <tbody>
        <tr v-for="p in positions" :key="p.id"
            :class="{ 'row-half': p.结转状态==='半结转' }">
          <td>{{ p.代码 }}</td>
          <td>{{ p.方向 }}</td>
          <td class="num">{{ p.手数 }}</td>
          <td class="num">{{ fmt(p.开仓价) }}</td>
          <td class="num">{{ fmt(p.浮盈) }}</td>
          <td>
            <span v-if="p.结转状态" :class="p.结转状态==='半结转' ? 'badge-half' : 'badge-full'">
              {{ p.结转状态 }}
            </span>
            <span v-else>—</span>
          </td>
        </tr>
      </tbody>
    </table>
    <h3>成交</h3>
    <table class="data-table">
      <thead><tr><th>时间</th><th>品种</th><th>方向</th><th>开平</th><th>手数</th><th>价</th><th>手续费</th><th>回执</th></tr></thead>
      <tbody>
        <tr v-for="t in trades" :key="t.id">
          <td>{{ t.成交时间 }}</td>
          <td>{{ t.代码 }}</td>
          <td>{{ t.方向 }}</td>
          <td>{{ t.开平 }}</td>
          <td class="num">{{ t.手数 }}</td>
          <td class="num">{{ fmt(t.成交价) }}</td>
          <td class="num">{{ fmt(t.手续费) }}</td>
          <td class="num">{{ t.回执号 }}</td>
        </tr>
      </tbody>
    </table>
    <h3>账仓同票联查</h3>
    <table class="data-table">
      <thead><tr><th>结转票号</th><th>交易日</th><th>结转状态</th><th>快照</th><th>日结行</th><th>同票仓位</th><th>账实一致</th><th>原因</th></tr></thead>
      <tbody>
        <tr v-for="c in carries" :key="c.结转票号"
            :class="{ 'row-half': c.结转状态==='半结转' }">
          <td class="num">{{ c.结转票号 }}</td>
          <td>{{ c.交易日 }}</td>
          <td>
            <span :class="c.结转状态==='半结转' ? 'badge-half' : 'badge-full'">{{ c.状态文案 || c.结转状态 }}</span>
          </td>
          <td class="num">{{ c.快照数 }}</td>
          <td class="num">{{ c.日结行数 }}</td>
          <td class="num">{{ c.同票仓位数 }}</td>
          <td>
            <span :class="c.账实一致 ? 'badge-full' : 'badge-half'">{{ c.账实一致 ? '对平' : '分叉' }}</span>
          </td>
          <td>{{ c.失败原因 || '—' }}</td>
        </tr>
        <tr v-if="!carries.length"><td colspan="8">暂无结转凭证</td></tr>
      </tbody>
    </table>
  </section>
  `,
  methods: {
    fmt: fmtNum,
    async refresh() {
      const pos = await api.positions();
      const tr = await api.trades();
      const ca = await api.carryConsistency();
      this.positions = pos.items || [];
      this.trades = tr.items || [];
      this.carries = ca.items || [];
    },
  },
};
