"""字段级语义与演示下一步。短路的判断结果用于展示或阻止继续办理。"""

LABELS = {
    "service_no": "车次或航班号",
    "class_label": "机构席舱中文名",
    "provider_ref": "机构引用",
    "departure_station": "始发站点引用",
    "arrival_station": "抵达站点引用",
    "sale_state": "当前销售状态",
    "sale_at": "未开售班次的开售时刻，其他情况为空串",
    "wait_supported": "机构是否可受理候补",
    "estimated_total_fen": "票面与地图接驳合计估价，分",
    "on_time": "按地图估计可按时到会",
    "within_budget": "全程估价是否在预算内",
    "eligible": "可售且同时满足时间和费用约束",
    "fare_within_budget": "仅比较票面能否满足预算",
    "threshold_fen": "低余额阈值，分",
    "fare_fen": "单人票面价格，分",
    "latest_station_arrival": "预留进站缓冲后的最晚到站时刻",
    "title": "班次或计划的显示名称",
    "cancellation_loss_fen": "原意向取消损失，分",
    "due_now_fen": "本次订金支出，分",
    "balance_due_fen": "后续尚需支付的尾款，分",
    "presale_order_ref": "原有款预订单引用",
    "intent": "供应方的办理意向",
    "can_deposit": "预算能覆盖当前订金",
    "can_cover_full_fare": "预算能覆盖整张票面",
    "recipient": "资料接收方服务",
    "purpose": "单次披露的办理用途",
    "subject_ref": "本人乘客档案引用",
    "context_ref": "此次行程引用",
    "fields": "仅请求的资料类别",
    "action": "下一步操作标识",
    "op": "售后报价类型 change 或 refund",
    "additional_fen": "改签补付款，分",
    "amount_fen": "分配给原支付记录的金额，分",
    "fee_fen": "售后手续费，分",
    "paid_total_fen": "原支付总额，分",
    "difference_fen": "已付总额减票面，分",
    "stale": "机构资料是否需要刷新",
    "prior_ticket_ref": "待替换的原票",
    "remove_transport_block": "已退票、建议撤回关联日程",
    "ride_minutes": "到站减出发的分钟数",
    "available": "可购买状态条数",
    "not_on_sale": "未开售条数",
    "sold_out": "售罄条数",
    "departed": "已出发条数",
    "institution_ref": "水务或供电机构编码",
    "masked_label": "机构展示的脱敏户名",
    "next_ref": "下一步查账/查表的引用",
    "water": "水务机构",
    "electric": "供电机构",
    "prepaid": "预付绑定数",
    "postpaid": "后付绑定数",
    "previous_fen": "更正前应缴金额，分",
    "prior_fen": "上一期账面金额，分",
    "current_fen": "本期或更正后金额，分",
    "delta_fen": "新旧金额差，分",
    "previous_version": "更正前版本",
    "projected_balance_fen": "充值后预计余额，分",
    "denom_fen": "所选固定充值面额，分",
    "trigger": "原规则接口使用的触发条件",
    "type": "触发器类别",
    "patch": "传给原接口的局部更新字段",
    "recheck_at": "恢复后建议重新读取机构数据的时间",
    "event_key": "提醒去重键",
    "observed_version": "通知中观察到的表计版本",
    "provider_refresh_available": "是否可向机构刷新状态",
    "operation": "银行或机构业务名",
    "intent_key": "归并同一办理目标的引用",
    "source_ref": "原支付来源引用",
}


def annotate(sample, basic, params):
    """描述嵌套字段；向查询结果添加的可选属性仍可在其他状态中省略。"""
    if isinstance(sample, dict):
        properties = {}
        for key, item in sample.items():
            label = LABELS.get(key) or (params[key][1] if key in params else key)
            properties[key] = describe(item, label, params)
        basic.update(properties=properties)
    elif isinstance(sample, list) and sample:
        child = describe(sample[0], "单项" + basic["description"], params)
        if isinstance(sample[0], dict):
            for row in sample[1:]:
                if isinstance(row, dict):
                    child["properties"].update(describe(row, "记录", params)["properties"])
        basic.update(items=child)
    return basic


def describe(value, label, params):
    kind = (
        "boolean"
        if isinstance(value, bool)
        else "integer"
        if isinstance(value, int)
        else "object"
        if isinstance(value, dict)
        else "array"
        if isinstance(value, list)
        else "string"
    )
    return annotate(value, {"type": kind, "description": label}, params)
