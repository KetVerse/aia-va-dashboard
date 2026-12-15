"""AIA Ops Dashboard page layout."""

AIA_OPS_PAGE = """
<|part|class_name=topbar|
<|navbar|lov={nav_links}|class_name=main-nav|>
<|part|class_name=filter-bar|
<|layout|columns=1 1 1|gap=12px|
<|part|
<|{aia_date_range}|date_range|label_start=Start Date|label_end=End Date|format=dd/MM/yyyy|on_change=on_aia_date|>
|>
<|part|
<div class="msc" data-key="aia_owner"><div class="msc-cap">Deal Owner</div><div class="msc-box"><span class="msc-text">All</span><span class="msc-arrow">▾</span></div><div class="msc-panel"></div></div>
<|{aia_owner_ms}|text|mode=raw|class_name=msc-data msc-data-aia_owner|>
|>
<|part|
<div class="msc wide" data-key="aia_campaign"><div class="msc-cap">UTM Campaign</div><div class="msc-box"><span class="msc-text">All</span><span class="msc-arrow">▾</span></div><div class="msc-panel"></div></div>
<|{aia_campaign_ms}|text|mode=raw|class_name=msc-data msc-data-aia_campaign|>
|>
|>
|>
|>

<|part|class_name=page-header|
# AIA Ops Dashboard

<|Refreshed at: {last_synced} IST|text|class_name=sync-stamp|>
|>

<|layout|columns=1 1 1|gap=8px|
<|part|class_name=kpi-card kpi-blue|
AIA Paid

<|{aia_kpi_aia_paid}|text|class_name=kpi-value|hover_text={aia_kpi_aia_paid_exact}|>
|>
<|part|class_name=kpi-card kpi-green|
Revenue Collected

<|{aia_kpi_collected}|text|class_name=kpi-value|hover_text={aia_kpi_collected_exact}|>
|>
<|part|class_name=kpi-card kpi-green|
MRR

<|{aia_kpi_mrr}|text|class_name=kpi-value|hover_text={aia_kpi_mrr_exact}|>
|>
|>

<|layout|columns=1 1 1 1|gap=8px|
<|part|class_name=kpi-card kpi-blue|
Leads

<|{aia_kpi_leads}|text|class_name=kpi-value|>
|>
<|part|class_name=kpi-card kpi-blue|
FT Started

<|{aia_kpi_ft_started}|text|class_name=kpi-value|hover_text={aia_kpi_ft_started_tip}|>
|>
<|part|class_name=kpi-card kpi-blue|
FT Activated

<|{aia_kpi_ft_activated}|text|class_name=kpi-value|hover_text={aia_kpi_ft_activated_tip}|>
|>
<|part|class_name=kpi-card kpi-red|
Refunds

<|{aia_kpi_refunds}|text|class_name=kpi-value|>
|>
|>

<|part|class_name=chart-card|
**Free Trial Customers Usage & Health** <|ⓘ|text|hover_text={aia_ft_tip}|class_name=info-ico|>

<|part|class_name=gridholder gridholder-aia_ft|
<|{aia_ft_json}|text|mode=raw|>
|>
<iframe src="/grid/aia_ft" class="grid-frame" style="width:100%;height:620px;border:none;"></iframe>
|>

<|part|class_name=chart-card|
**FT Started vs Activated Trend** <|ⓘ|text|hover_text={aia_ft_trend_tip}|class_name=info-ico|>

<|chart|figure={aia_ft_trend_fig}|plot_config={trend_config}|>
|>

<|part|class_name=chart-card|
**AiA Enterprise: GM x Deal Stage** <|ⓘ|text|hover_text={aia_ent_tip}|class_name=info-ico|>

<|part|class_name=gridholder gridholder-aia_ent|
<|{aia_ent_json}|text|mode=raw|>
|>
<iframe src="/grid/aia_ent" class="grid-frame" style="width:100%;height:200px;border:none;"></iframe>
|>

<|part|class_name=chart-card|
**AiA Enterprise: Free Trial Customers Usage & Health** <|ⓘ|text|hover_text={aia_ent_ft_tip}|class_name=info-ico|>

<|part|class_name=gridholder gridholder-aia_ent_ft|
<|{aia_ent_ft_json}|text|mode=raw|>
|>
<iframe src="/grid/aia_ent_ft" class="grid-frame" style="width:100%;height:360px;border:none;"></iframe>
|>

<|part|class_name=chart-card|
**GM Performance**

<|part|class_name=gridholder gridholder-aia_gm|
<|{aia_gm_json}|text|mode=raw|>
|>
<iframe src="/grid/aia_gm" class="grid-frame" style="width:100%;height:560px;border:none;"></iframe>
|>

<|part|class_name=chart-card|
**AIA + VA Incentive Tracker** <|ⓘ|text|hover_text={aia_incentive_tip}|class_name=info-ico|>

<|part|class_name=gridholder gridholder-aia_incentive|
<|{aia_incentive_json}|text|mode=raw|>
|>
<iframe src="/grid/aia_incentive" class="grid-frame" style="width:100%;height:480px;border:none;"></iframe>
|>

<|part|class_name=chart-card|
**Unmapped Deals & Signups** <|ⓘ|text|hover_text={aia_pocgap_tip}|class_name=info-ico|>

<|part|class_name=gridholder gridholder-aia_pocgap|
<|{aia_pocgap_json}|text|mode=raw|>
|>
<iframe src="/grid/aia_pocgap" class="grid-frame" style="width:100%;height:560px;border:none;"></iframe>
|>

<|layout|columns=1 1|gap=16px|
<|part|class_name=chart-card|
**Channel Distribution**  (click a slice to filter the page)

<|part|class_name=gridholder pieholder-aia_channel|
<|{aia_channel_pie_json}|text|mode=raw|>
|>
<|part|class_name=piebridge piebridge-aia_channel|
<|{aia_channel_click}|input|on_change=on_aia_channel_click|change_delay=0|>
|>
<iframe src="/pie/aia_channel" class="grid-frame" style="width:100%;height:430px;border:none;"></iframe>

<|part|class_name=active-filter|render={aia_filter_label != ""}|
<|{aia_filter_label}|text|> <|Show All|button|on_action=on_aia_channel_reset|class_name=reset-btn|>
|>
|>
<|part|class_name=chart-card|
**Discard Reasons**

<|{aia_discard_df}|table|page_size=10|class_name=data-table|>
|>
|>

<|layout|columns=1 1|gap=16px|
<|part|class_name=chart-card|
**Parked Reasons**

<|{aia_parked_df}|table|page_size=10|class_name=data-table|>
|>
<|part|class_name=chart-card|
**Closed Lost Reasons**

<|{aia_lost_df}|table|page_size=10|class_name=data-table|>
|>
|>
"""
