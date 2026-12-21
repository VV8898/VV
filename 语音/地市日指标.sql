SELECT 
    t1.`日期`,
    t1.`市`,
    /* EPS */
    ROUND(t1.`EPS FB 网络接通率(%)`, 2) AS `EPS FB 网络接通率(%)`,
    ROUND(t1.`EPS FB 掉话率(%)`, 2) AS `EPS FB 掉话率(%)`,
    ROUND(t1.`EPS FB 回落成功率(%)`, 2) AS `EPS FB 回落成功率(%)`,
    ROUND(t1.`EPS FB 平均回落时延(ms)`, 2) AS `EPS FB 平均回落时延(ms)`,
    ROUND(t1.`EPS FB 2.5秒内返回占比(%)`, 2) AS `EPS FB 2.5秒内返回占比(%)`,
    ROUND(t1.`EPS FB-EPS FB 平均接续时长(ms)`, 2) AS `EPS FB-EPS FB 平均接续时长(ms)`,
    ROUND(t2.`RTP上行丢包率`, 2) AS epsfb_RTP上行丢包率,
    ROUND(t2.`RTP下行丢包率`, 2) AS epsfb_RTP下行丢包率,
    /* VONR */
    ROUND(t2.`EPS FB语音本端无线单通率`, 2) AS `EPS FB语音本端无线单通率`,
    ROUND(t1.`VoNR 网络接通率(%)`, 2) AS `VoNR 网络接通率(%)`,
    ROUND(t1.`VoNR 掉话率(%)`, 2) AS `VoNR 掉话率(%)`,
    ROUND(t1.`VoNR 54切换呼叫比(%)`, 2) AS `VoNR 54切换呼叫比(%)`,
    ROUND(t1.`VoNR-VoNR 平均接续时长(ms)`, 2) AS `VoNR-VoNR 平均接续时长(ms)`,
    ROUND(t4.`RTP上行丢包率`, 2) AS vonr_RTP上行丢包率,
    ROUND(t4.`RTP下行丢包率`, 2) AS vonr_RTP下行丢包率,
    ROUND(t4.`VoNR语音本端无线单通率`, 2) AS `VoNR语音本端无线单通率`,
    /* VOLTE */
    ROUND(t3.`呼叫接通率（MOC+MTC）`, 2) AS `呼叫接通率（MOC+MTC）`,
    ROUND(t3.`网络接通率(MOC+MTC)`, 2) AS `网络接通率(MOC+MTC)`,
    ROUND(t3.`VoLTE 掉话率`, 2) AS `VoLTE 掉话率`,
    ROUND(t3.`平均呼叫接续时长(V2V)(ms)`, 2) AS `平均呼叫接续时长(V2V)(ms)`,
    ROUND(t5.`RTP上行丢包率`, 2) AS VoLTE_RTP上行丢包率,
    ROUND(t5.`VoLTE语音本端无线单通率`, 2) AS `VoLTE语音本端无线单通率`,
    
    /* 掉话 */
    ROUND(t1.`VoNR 应答次数`, 0) AS `VoNR 应答次数`,
    ROUND(t1.`VoNR 掉话次数`, 0) AS `VoNR 掉话次数`,
    ROUND(t1.`EPS FB 应答次数`, 0) AS `EPS FB 应答次数`,
    ROUND(t1.`EPS FB 掉话次数`, 0) AS `EPS FB 掉话次数`,
    ROUND(t3.`应答次数`, 0) AS `应答次数`,
    ROUND(t3.`VoLTE 掉话次数`, 0) AS `VoLTE 掉话次数`,
    
    /* 单通*/
    ROUND(t4.`VoNR语音通话总数`, 0) AS `VoNR语音通话总数`,
    ROUND(t4.`VoNR语音本端无线单通通话数`, 0) AS `VoNR语音本端无线单通通话数`,
    ROUND(t2.`EPS FB语音通话总数`, 0) AS `EPS FB语音通话总数`,
    ROUND(t2.`EPS FB语音本端无线单通通话数`, 0) AS `EPS FB语音本端无线单通通话数`,
    ROUND(t5.`VoLTE语音通话总数`, 0) AS `VoLTE语音通话总数`,
    ROUND(t5.`VoLTE语音本端无线单通通话数`, 0) AS `VoLTE语音本端无线单通通话数`,
    
    -- (t4.`VoNR语音本端无线单通通话数`/t4.`VoNR语音通话总数`)*100 AS `VoNR语音本端无线单通率(%)`,
    -- (t2.`EPS FB语音本端无线单通通话数`/t2.`EPS FB语音通话总数`)*100 AS `EPS FB语音本端无线单通率(%)`,
    -- (t5.`VoLTE语音本端无线单通通话数`/t5.`VoLTE语音通话总数`)*100 AS `VoLTE语音本端无线单通率(%)`,
    
    (t4.`VoNR语音本端无线单通通话数`+t2.`EPS FB语音本端无线单通通话数`+t5.`VoLTE语音本端无线单通通话数`)/(t4.`VoNR语音通话总数`+t2.`EPS FB语音通话总数`+t5.`VoLTE语音通话总数`)*100 AS `语音本端无线单通率`,
    (t1.`VoNR 掉话次数`+t1.`EPS FB 掉话次数`+t3.`VoLTE 掉话次数`)/(t1.`VoNR 应答次数`+t1.`EPS FB 应答次数`+t3.`应答次数`)*100 AS `掉话率`,
    (1-((t4.`VoNR语音本端无线单通通话数`+t2.`EPS FB语音本端无线单通通话数`+t5.`VoLTE语音本端无线单通通话数`)/(t4.`VoNR语音通话总数`+t2.`EPS FB语音通话总数`+t5.`VoLTE语音通话总数`)))*(1-((t1.`VoNR 掉话次数`+t1.`EPS FB 掉话次数`+t3.`VoLTE 掉话次数`)/(t1.`VoNR 应答次数`+t1.`EPS FB 应答次数`+t3.`应答次数`)))*100 AS `语音业务完好率`
FROM 
    (SELECT 
        `日期`, `市`,
        AVG(`EPS FB 网络接通率(%)`) AS `EPS FB 网络接通率(%)`,
        AVG(`EPS FB 掉话率(%)`) AS `EPS FB 掉话率(%)`,
        AVG(`EPS FB 回落成功率(%)`) AS `EPS FB 回落成功率(%)`,
        AVG(`EPS FB 平均回落时延(ms)`) AS `EPS FB 平均回落时延(ms)`,
        AVG(`EPS FB 2.5秒内返回占比(%)`) AS `EPS FB 2.5秒内返回占比(%)`,
        AVG(`EPS FB-EPS FB 平均接续时长(ms)`) AS `EPS FB-EPS FB 平均接续时长(ms)`,
        AVG(`VoNR 网络接通率(%)`) AS `VoNR 网络接通率(%)`,
        AVG(`VoNR 掉话率(%)`) AS `VoNR 掉话率(%)`,
        AVG(`VoNR 54切换呼叫比(%)`) AS `VoNR 54切换呼叫比(%)`,
        AVG(`VoNR-VoNR 平均接续时长(ms)`) AS `VoNR-VoNR 平均接续时长(ms)`,
        SUM(`EPS FB 应答次数`) AS `EPS FB 应答次数`,
        SUM(`EPS FB 掉话次数`) AS `EPS FB 掉话次数`,
        SUM(`VoNR 应答次数`) AS `VoNR 应答次数`,
        SUM(`VoNR 掉话次数`) AS `VoNR 掉话次数`
     FROM `5gsaims业务地市指标分析`
     GROUP BY `日期`, `市`) t1
LEFT JOIN 
    (SELECT 
        `日期`, `市`,
        AVG(`RTP上行丢包率(%)`) AS `RTP上行丢包率`,
        AVG(`RTP下行丢包率(%)`) AS `RTP下行丢包率`,
        AVG(`EPS FB语音本端无线单通率(%)`) AS `EPS FB语音本端无线单通率`,
        SUM(`EPS FB语音通话总数`) AS `EPS FB语音通话总数`,
        SUM(`EPS FB语音本端无线单通通话数`) AS `EPS FB语音本端无线单通通话数`
     FROM `epsfb媒体地市分析`
     GROUP BY `日期`, `市`) t2 ON t1.`日期` = t2.`日期` AND t1.`市` = t2.`市`
LEFT JOIN 
    (SELECT 
        `日期`, `市`,
        AVG(`呼叫接通率(%)`) AS `呼叫接通率（MOC+MTC）`,
        AVG(`网络接通率(%)`) AS `网络接通率(MOC+MTC)`,
        AVG(`VoLTE 掉话率(%)`) AS `VoLTE 掉话率`,
        AVG(`平均呼叫接续时长(V2V)(ms)`) AS `平均呼叫接续时长(V2V)(ms)`,
        SUM(`应答次数`) AS `应答次数`,
        SUM(`VoLTE 掉话次数`) AS `VoLTE 掉话次数`
     FROM `kpi地市分析`
     GROUP BY `日期`, `市`) t3 ON t1.`日期` = t3.`日期` AND t1.`市` = t3.`市`
LEFT JOIN 
    (SELECT 
        `日期`, `市`,
        AVG(`RTP上行丢包率(%)`) AS `RTP上行丢包率`,
        AVG(`RTP下行丢包率(%)`) AS `RTP下行丢包率`,
        AVG(`VoNR语音本端无线单通率(%)`) AS `VoNR语音本端无线单通率`,
        SUM(`VoNR语音通话总数`) AS `VoNR语音通话总数`,
        SUM(`VoNR语音本端无线单通通话数`) AS `VoNR语音本端无线单通通话数`
     FROM `vonr媒体会话指标地市分析`
     GROUP BY `日期`, `市`) t4 ON t1.`日期` = t4.`日期` AND t1.`市` = t4.`市`
LEFT JOIN 
    (SELECT 
        `日期`, `市`,
        AVG(`RTP上行丢包率(%)`) AS `RTP上行丢包率`,
        AVG(`VoLTE语音本端无线单通率(%)`) AS `VoLTE语音本端无线单通率`,
        SUM(`VoLTE语音通话总数`) AS `VoLTE语音通话总数`,
        SUM(`VoLTE语音本端无线单通通话数`) AS `VoLTE语音本端无线单通通话数`
     FROM `媒体会话指标地市分析`
     GROUP BY `日期`, `市`) t5 ON t1.`日期` = t5.`日期` AND t1.`市` = t5.`市`
 -- WHERE t1.`市` IN ('[210] 江门')
ORDER BY t1.`日期`, t1.`市`;


/* 
DELETE FROM `VoNR媒体会话指标地市分析`
WHERE `日期` >= '2026-06-04';
*/