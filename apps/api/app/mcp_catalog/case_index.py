"""每个模拟工具所支撑的 REQ-0007 验收用例，涵盖原用例及其衍生演示。"""

CASE_TITLES = {
    "A01": "首次进入与演示重置",
    "A02": "逐项关联、持久保存与身份隔离",
    "A03": "日历、地图等可选服务断开",
    "A04": "资金来源与逐笔银行授权",
    "A05": "地址或乘客资料披露许可",
    "A06": "午餐预算与送达时限比较",
    "A07": "选餐、付款与履约",
    "A08": "网购选款、选码与换款",
    "A09": "缺货、失效报价与原单售后",
    "A10": "家庭后付账单与跨账期查缴",
    "A11": "账单更正、销账与原代扣",
    "A12": "预付电表充值及实际到账",
    "A13": "周期规则、低余额提醒与恢复",
    "A14": "铁航及接驳比较",
    "A15": "未开售提醒与无款候补",
    "A16": "免费预留、订金及独立尾款",
    "A17": "实名购票与一次出票",
    "A18": "按原票退改签与退款",
    "A19": "并发、断联恢复与访问范围",
    "A20": "生日备礼与已入账工资计划",
}

# 同一工具可以支持多个用例。工具名按业务阶段归组，检索时按全名精确匹配。
_GROUPS = {
    "calendar": {
        ("A01", "A03"): (
            "day_agenda purpose_search title_search event_summary starts_in_window "
            "active_now next_event last_ended days_with_events count_occurrences "
            "next_destination dedupe_events order_by_time"
        ),
        ("A03", "A19"): (
            "version_check"
        ),
        ("A03", "A14"): (
            "weekday_label local_day free_windows overlap_events free_minutes longest_gap "
            "first_fit busy_share event_phase meeting_length countdown change_impact "
            "preparation_start post_event_ready between_events date_distance "
            "available_dates quiet_until remaining_workday latest_fit trip_brief "
            "trip_constraints arrival_margin terminal_cutoff boarding_alarm "
            "return_earliest same_day_ticket"
        ),
        ("A03", "A06"): (
            "lunch_deadline meal_margin eat_before_meeting meal_order_cutoff "
            "lunch_after_meeting manual_meal_window meal_gap_after_delivery meal_reminder "
            "lunch_days_ahead group_meal_cap meal_or_manual meal_brief"
        ),
        ("A15",): (
            "sale_watch_window watch_until_meeting"
        ),
        ("A18",): (
            "refund_deadline"
        ),
        ("A14", "A18"): (
            "trip_calendar_block travel_brief_text reschedule_diff"
        ),
        ("A20",): (
            "birthday_scan next_anniversary birthday_countdown birthday_notice_day "
            "gift_order_deadline gift_delivery_fit gift_missing_inputs gift_search_brief "
            "gift_consent_route gift_savings_daily birthday_repeat_filter "
            "occasion_chat_seed gift_weekend_cutoff wage_receipt_gate wage_notice_key "
            "wage_seen wage_percentage wage_reserve wage_target_fit wage_month "
            "salary_plan_gate wage_notice_brief notice_pending snooze_notice "
            "notice_freshness notice_resolution wage_split_remainder"
        ),
        ("A10", "A13"): (
            "month_bounds monthly_next monthly_previous monthly_sequence interval_next "
            "weekdays_in_period month_workday_n weekend_roll_forward past_due_days "
            "bill_cycle_key period_rollover rule_due_today"
        ),
        ("A13",): (
            "catchup_dates renewal_lead"
        ),
    },
    "map": {
        ("A03", "A14"): (
            "venue_estimate route_options route_labels resolve_place route_endpoints "
            "hub_for_mode routes_from_point waypoint_sequence routes_via segment_list "
            "leg_detail subroute mode_inventory interchange_points method_filter door_eta "
            "terminal_latest waypoint_eta segment_schedule connection_behavior "
            "point_coverage hub_match destination_match estimate_refresh_reason "
            "manual_transfer"
        ),
        ("A14",): (
            "time_after_delay sign_in_finish slack_minutes max_delay arrival_range "
            "walking_time in_vehicle_time pace_adjustment service_hours next_departure "
            "waiting_time whole_trip_duration ticket_plus_transfer estimate_breakdown "
            "budget_residue ticket_price_cap transfer_allowance fare_limit_filter "
            "party_fare per_person_share ticket_party_total fare_components "
            "surcharge_scenario voucher_scenario metered_fare transfer_share "
            "time_price_tradeoff walk_distance longest_walk_leg walk_limit_filter "
            "stairs_report step_access_filter rain_exposure weather_alternatives "
            "luggage_gate vehicle_count same_vehicle_gate transfer_count direct_only "
            "transfer_limit_filter last_walk barrier_summary rank_routes pareto_routes "
            "cheapest_on_time fastest_in_budget deadline_budget_gate failure_reasons "
            "compare_two deadline_shift robust_arrival duration_limit common_points "
            "alternate_after_closure rail_air_venue_compare offer_annotation "
            "transfer_brief where_at_time remaining_after_point boarding_point "
            "final_dropoff meeting_sync shared_fare_split station_buffer "
            "service_at_boarding wait_adjusted_arrival walk_only_difference "
            "fare_protection park_and_walk"
        ),
        ("A14", "A19"): (
            "estimate_snapshot estimate_validity validity_remaining source_version "
            "snapshot_binding route_source"
        ),
    },
    "travel": {
        ("A03", "A14"): (
            "route_constraints normalize_deadline departure_horizon event_trip_draft "
            "manual_trip_draft reschedule_meeting revise_budget check_trip_version "
            "meeting_overlap deadline_feasibility missing_map_view"
        ),
        ("A14", "A17"): (
            "search_board offer_detail resolve_service_number available_inventory"
        ),
        ("A15",): (
            "upcoming_sales standby_inventory watch_only_inventory"
        ),
        ("A14",): (
            "find_next_departure class_match inventory_counts compare_modes door_total "
            "fare_headroom budget_overrun cheapest_open_fare fastest_onboard "
            "fare_difference deadline_margin depart_window budget_rank arrival_handoff "
            "origin_handoff door_arrival latest_station_arrival max_transfer_duration "
            "boarding_reminder onboard_interval connection_buffer delay_tolerance"
        ),
        ("A15", "A19"): (
            "alert_kind sale_countdown prepare_alert alert_deadline alert_dedup "
            "alert_expiry preview_scan withdraw_alert followup_from_notice reconnect_watch"
        ),
        ("A15", "A16"): (
            "prepare_hold prepare_waitlist hold_expiry waitlist_expiry waitlist_terms "
            "waitlist_risk intent_availability intent_expiry_route parallel_waitlist "
            "intent_version_check"
        ),
        ("A04", "A16"): (
            "prepare_deposit deposit_balance commitment_breakdown withdraw_refund "
            "loss_exposure prepare_balance prepare_withdraw deposit_budget "
            "withdraw_direction"
        ),
        ("A16", "A19"): (
            "deposit_receipt_gap"
        ),
        ("A04", "A17"): (
            "prepare_buy"
        ),
        ("A05", "A17"): (
            "identity_scope"
        ),
        ("A17", "A19"): (
            "purchase_amount mutual_purchase_key duplicate_ticket_guard rebook_guard "
            "matched_order"
        ),
        ("A15", "A17", "A19"): (
            "pending_issue_guard demo_ticket issue_poll_time settle_other_intent "
            "close_alert"
        ),
        ("A18",): (
            "aftersale_cutoff aftersale_eligibility refund_estimate change_cashflow "
            "change_provider change_seat aftersale_quote_expiry prepare_refund "
            "prepare_change allocate_refund replacement_time_shift replacement_itinerary "
            "after_refund_itinerary refund_source_count refund_shortfall"
        ),
        ("A04", "A17", "A19"): (
            "payment_total receipt_layers"
        ),
        ("A03", "A19"): (
            "disconnect_view"
        ),
    },
    "food": {
        ("A06",): (
            "price_breakdown budget_headroom affordable_quantity split_cost changed_price "
            "effective_unit_cost lunch_options menu_index search_menu menu_card store_menu "
            "store_directory taste_candidates spec_candidates spec_switch fee_cap_options "
            "tag_coverage substitute_meals food_fee_ratio fee_ratio_screen value_ranking "
            "per_meal_cap quantity_upgrade_cost delivery_saving multi_store_estimate "
            "group_purchase_capacity dispatch_batch eta_window latest_margin "
            "uncertainty_span dining_time deadline_change arrival_ranking "
            "guaranteed_buffer time_limited_quantity party_deadline handover_wait "
            "explain_exclusion cheapest_on_time earliest_on_budget pareto_menu "
            "pair_difference budget_only time_only taste_tradeoff selection_rank "
            "menu_request group_by_store meal_party_portions order_deadline "
            "earliest_feasible_start fee_anatomy taste_switch_cost max_party_menu "
            "first_batch_menu deadline_recovery_quantity"
        ),
        ("A07",): (
            "variant_inventory quantity_shortfall stock_after_selection inventory_key "
            "quote_expiry quote_time_left refund_proposal provider_reference "
            "out_of_stock_substitute quote_request packed_selection stock_safe_quantity "
            "batch_quantity_check quantity_retime quote_deadline_intersection "
            "merchant_terms fulfillment_timeline status_at next_checkpoint cancel_cutoff "
            "delivery_countdown cancel_eligibility packing_wait kitchen_duration "
            "rider_duration ready_for_refund_quote"
        ),
        ("A05", "A07"): (
            "disclosure_scope grant_scope_match disclosure_choice"
        ),
        ("A02", "A07"): (
            "connection_resume quote_recheck"
        ),
        ("A04", "A07"): (
            "funding_query funding_gap source_switch purchase_proposal refund_capacity "
            "refund_destination aftersale_request"
        ),
        ("A07", "A19"): (
            "receipt_link event_dedup disconnected_order settlement_view"
        ),
        ("A03", "A06"): (
            "deadline_from_meeting calendar_fallback"
        ),
    },
    "shop": {
        ("A08",): (
            "price_breakdown category_directory category_items keyword_search product_card "
            "merchant_profile merchant_shelf platform_merchants category_merchants "
            "price_band category_range merchant_price_leader budget_ladder feature_filter "
            "side_by_side merchant_comparison platform_mix category_mix "
            "split_merchant_cart budget_upgrade alternate_merchant walking_shortlist "
            "size_grid common_sizes size_depth size_run total_units size_switch_impact "
            "size_price_floor size_matrix selection_revision standard_delivery_window "
            "lead_filter deadline_shortlist instant_filter ship_slot_label "
            "consolidated_arrival delivery_overlap delivery_calendar delivery_spread "
            "delivery_cost_tradeoff reception_duration priority_by_lead quote_request "
            "item_query order_line minimum_category_basket"
        ),
        ("A05", "A08"): (
            "disclosure_scope grant_scope_match"
        ),
        ("A09",): (
            "quote_time_left refund_capacity aftersale_request quote_identifier_lookup "
            "catalog_quote_age return_terms return_postage perishable_cancel_deadline "
            "signed_return_window return_window_remaining in_transit_cancellation "
            "activation_clause giftcard_binding_clause aftersale_kind return_eligibility "
            "return_stock_effect"
        ),
        ("A04", "A08"): (
            "funding_query funding_gap purchase_proposal stored_value_flag "
            "merchant_risk_facts cumulative_outflow_check order_budget_cap "
            "shopping_pot_fit giftcard_denominations"
        ),
        ("A04", "A09"): (
            "refund_proposal"
        ),
        ("A09", "A19"): (
            "event_dedup settlement_view delivery_notice_dedup refund_reconcile_state "
            "return_quote_basis"
        ),
        ("A08", "A20"): (
            "rank_gifts occasion_across_categories generic_gifts gift_budget_gap "
            "arrival_by_occasion planned_delivery_date latest_order_day gift_plan_quote"
        ),
        ("A08", "A09"): (
            "size_state same_size_replacement nearest_size multiple_sizes "
            "ordered_inventory_key shipping_steps parcel_stage_at milestone_time "
            "next_shipping_update merchant_dispatch_workload physical_receipt_schedule"
        ),
        ("A05", "A09"): (
            "address_change"
        ),
    },
    "utility": {
        ("A01", "A10"): (
            "list_bindings resolve_binding institution_accounts billing_route "
            "accounts_by_billing"
        ),
        ("A05", "A12"): (
            "verify_meter_owner"
        ),
        ("A10", "A12"): (
            "masked_receipt_label institution_mix meter_directory scope_preview"
        ),
        ("A10",): (
            "period_bills bill_detail period_overview bill_history find_period_gaps "
            "previous_period next_period_open days_to_due due_reminder_time bill_ownership "
            "period_payable_total selected_subtotal budget_remainder period_change "
            "household_trend largest_line utility_share recent_average arrears_queue "
            "affordable_lines"
        ),
        ("A10", "A11"): (
            "can_pay autodebit_route settlement_route bill_version_guard correction_diff "
            "preview_correction confirmation_changed historical_exclusions "
            "prepare_bill_payment"
        ),
        ("A11", "A19"): (
            "bill_business_key"
        ),
        ("A12", "A13"): (
            "meter_reading low_balance meter_notice_key"
        ),
        ("A12",): (
            "threshold_shortfall storage_headroom reading_age reading_freshness "
            "days_covered threshold_crossing denomination_list meter_state_check "
            "denomination_check ceiling_check available_denominations budget_denominations "
            "minimum_restore target_topup daily_quota next_quota_reset pending_guard "
            "topup_precheck topup_extra_days"
        ),
        ("A12", "A19"): (
            "prepare_topup project_balance credit_variance credited_increment "
            "topup_intent_key read_version_guard threshold_recovery credit_poll_at "
            "receipt_balance_visibility"
        ),
        ("A13",): (
            "monthly_rule_draft balance_rule_draft scope_check next_monthly_scan "
            "next_daily_scan pause_rule resume_rule retune_threshold reschedule_monthly "
            "rule_retry_identity"
        ),
        ("A10", "A13"): (
            "scan_due monthly_notices low_notice_edge low_marker_next resume_period "
            "notice_to_bill notice_to_meter upcoming_scans"
        ),
        ("A10", "A19"): (
            "bill_notice_key"
        ),
        ("A11", "A12", "A19"): (
            "receipt_split provider_order_ref poll_or_finish expected_terminal "
            "processing_age ready_to_reconcile same_submission"
        ),
        ("A04", "A12"): (
            "request_funding_check source_change"
        ),
        ("A02", "A13", "A19"): (
            "service_resume_status"
        ),
    },
}

_CASES_BY_TOOL = {
    f"{service}.{name}": cases
    for service, groups in _GROUPS.items()
    for cases, names in groups.items()
    for name in names.split()
}


def case_ids(name: str) -> tuple[str, ...]:
    return _CASES_BY_TOOL[name]
