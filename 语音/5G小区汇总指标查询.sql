SELECT 
    t1.`开始时间`,
    -- t1.`起始5G小区`,
    t1.`VoNR 网络接通次数`,
    t1.`VoNR 网络试呼次数`,
    ROUND(t1.`VoNR 网络接通率(%)`,4) AS `VoNR 网络接通率(%)`,
    t1.`VoNR 掉话次数`,
    t1.`VoNR 应答次数`,
    ROUND(t1.`VoNR 掉话率(%)`,6) AS `VoNR 掉话率(%)`,
    t1.`VoNR 切换成功次数`,
    t1.`VoNR 切换请求次数`,
    ROUND(t1.`VoNR 切换成功率(%)`,4) AS `VoNR 切换成功率(%)`,
    t1.`VoNR 54切换成功次数`,
    t1.`VoNR 54切换请求次数`,
    ROUND(t1.`VoNR 54切换成功率(%)`,4) AS `VoNR 54切换成功率(%)`,
    t2.`VoNR语音通话总数`,
    t2.`VoNR语音本端无线单通通话数`,
    ROUND(t2.`VoNR语音本端无线单通率`, 6) AS `VoNR语音本端无线单通率(%)`,
    t2.`RTP上行期望包数`,
    t2.`RTP上行丢包数`,
    ROUND(t2.`RTP上行丢包率`, 6) AS `VoNR_RTP上行丢包率(%)`,
    t2.`RTP下行期望包数`,
    t2.`RTP下行丢包数`,
    ROUND(t2.`RTP下行丢包率`, 6) AS `VoNR_RTP下行丢包率(%)`
FROM 
    (
        SELECT 
            `开始时间`,
            -- `起始5G小区`,
            SUM(`VoNR 网络接通次数`) AS `VoNR 网络接通次数`,
            SUM(`VoNR 网络试呼次数`) AS `VoNR 网络试呼次数`,
            (SUM(`VoNR 网络接通次数`))/(SUM(`VoNR 网络试呼次数`)) AS `VoNR 网络接通率(%)`,
            SUM(`VoNR 掉话次数`) AS `VoNR 掉话次数`,
            SUM(`VoNR 应答次数`) AS `VoNR 应答次数`,
            (SUM(`VoNR 掉话次数`))/(SUM(`VoNR 应答次数`)) AS `VoNR 掉话率(%)`,
            (SUM(`VoNR Xn切换成功次数`)+SUM(`VoNR N2切换成功次数`)) AS  `VoNR 切换成功次数`,
            (SUM(`VoNR Xn切换请求次数`)+SUM(`VoNR N2切换请求次数`)) AS `VoNR 切换请求次数`,
            (SUM(`VoNR Xn切换成功次数`)+SUM(`VoNR N2切换成功次数`))/(SUM(`VoNR Xn切换请求次数`)+SUM(`VoNR N2切换请求次数`)) AS `VoNR 切换成功率(%)`,
            SUM(`VoNR 54切换成功次数`) AS `VoNR 54切换成功次数`,
            SUM(`VoNR 54切换请求次数`) AS `VoNR 54切换请求次数`,
            (SUM(`VoNR 54切换成功次数`)/SUM(`VoNR 54切换请求次数`)) AS `VoNR 54切换成功率(%)`
            
        FROM `5gsaims业务起始小区指标分析`
        WHERE `开始时间` BETWEEN '2026-08-18' AND '2026-08-25' AND `起始5G小区` IN (SELECT temp.id FROM temp)
            /*AND `起始5G小区` IN (
                12615753 * 4096 + 2,
                12617509 * 4096 + 1
            )*/
        GROUP BY `开始时间`
    ) t1
LEFT JOIN 
    (
        SELECT 
            `开始时间`,
            -- `起呼NCI`,
            SUM(`VoNR语音通话总数`) AS `VoNR语音通话总数`,
            SUM(`VoNR语音本端无线单通通话数`) AS `VoNR语音本端无线单通通话数`,
            (SUM(`VoNR语音本端无线单通通话数`) / SUM(`VoNR语音通话总数`)) AS `VoNR语音本端无线单通率`,
            SUM(`RTP上行期望包数`) AS `RTP上行期望包数`,
            SUM(`RTP上行丢包数`) AS `RTP上行丢包数`,
            (SUM(`RTP上行丢包数`) / SUM(`RTP上行期望包数`)) AS `RTP上行丢包率`,
            SUM(`RTP下行期望包数`) AS `RTP下行期望包数`,
            SUM(`RTP下行丢包数`) AS `RTP下行丢包数`,
            (SUM(`RTP下行丢包数`) / SUM(`RTP下行期望包数`)) AS `RTP下行丢包率`
        FROM `vonr媒体会话指标小区分析`
        WHERE `开始时间` BETWEEN '2026-08-18' AND '2026-08-25' AND `起呼NCI` IN (SELECT temp.id FROM temp)
            /*AND `起呼NCI` IN (
                12615753 * 4096 + 2,
                12617509 * 4096 + 1
            )*/
        GROUP BY `开始时间` -- , `起呼NCI`
    ) t2
    ON t1.`开始时间` = t2.`开始时间` 
    -- AND t1.`起始5G小区` = t2.`起呼NCI`
ORDER BY t1.`开始时间`-- ,t1.`起始5G小区`;