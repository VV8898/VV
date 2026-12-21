SELECT 
    t1.`开始时间`,
    t1.`起始5G小区`,
    CONCAT_WS('-', '460-00', t1.`起始5G小区` DIV 4096, MOD(t1.`起始5G小区`, 4096)) AS 'CGI',
    ROUND(t1.`VoNR 掉话次数`,0) AS `VoNR 掉话次数`,
    ROUND(t1.`VoNR 应答次数`) AS `VoNR 应答次数`,
    ROUND((t1.`VoNR 掉话次数`/t1.`VoNR 应答次数`),4) AS `VoNR 掉话率(%)`,
    ROUND(t2.`RTP上行丢包数`,0) AS `RTP上行丢包数`,
    ROUND(t2.`RTP上行期望包数`,0) AS `RTP上行期望包数`,
    ROUND((t2.`RTP上行丢包数`/t2.`RTP上行期望包数`),4) AS `RTP上行丢包率(%)`,
    ROUND(t2.`RTP下行丢包数`,0) AS `RTP下行丢包数`,
    ROUND(t2.`RTP下行期望包数`,0) AS `RTP下行期望包数`,
    ROUND((t2.`RTP下行丢包数`/t2.`RTP下行期望包数`),4) AS `RTP下行丢包率(%)`,
    ROUND(t2.`VoNR语音本端无线单通通话数`,0) AS `VoNR语音本端无线单通通话数`,
    ROUND(t2.`VoNR语音通话总数`,0) AS `VoNR语音通话总数`,
    ROUND((t2.`VoNR语音本端无线单通通话数`/t2.`VoNR语音通话总数`),4) AS `VoNR语音本端无线单通率(%)`   
  
    
FROM 
    (
        SELECT 
        `开始时间`,
        `起始5G小区`, 
        AVG(`5gsaims业务起始小区指标分析`.`VoNR 掉话次数`) AS `VoNR 掉话次数`,
        AVG(`5gsaims业务起始小区指标分析`.`VoNR 应答次数`) AS `VoNR 应答次数`
        FROM `5gsaims业务起始小区指标分析`
        WHERE `开始时间` BETWEEN '2026-12-01' AND '2026-12-24'
        AND `起始5G小区` IN (52233555969

          )
        GROUP BY `起始5G小区`,`开始时间`
    ) t1
INNER JOIN 
    (
        SELECT 
        `开始时间`,
        `起呼NCI`, 
        AVG(`vonr媒体会话指标小区分析`.`RTP上行丢包数`) AS `RTP上行丢包数`,
        AVG(`vonr媒体会话指标小区分析`.`RTP上行期望包数`) AS `RTP上行期望包数`,
        AVG(`vonr媒体会话指标小区分析`.`RTP下行丢包数`) AS `RTP下行丢包数`,
        AVG(`vonr媒体会话指标小区分析`.`RTP下行期望包数`) AS `RTP下行期望包数`,
        AVG(`vonr媒体会话指标小区分析`.`VoNR语音本端无线单通通话数`) AS `VoNR语音本端无线单通通话数`,
        AVG(`vonr媒体会话指标小区分析`.`VoNR语音通话总数`) AS `VoNR语音通话总数`
        FROM `vonr媒体会话指标小区分析`
        WHERE `开始时间` BETWEEN '2026-12-01' AND '2026-12-24'
        AND `起呼NCI` IN (52233555969

          )
        GROUP BY `起呼NCI`,`开始时间`
        
    ) t2 
    ON t1.`起始5G小区` = t2.`起呼NCI` AND t1.`开始时间` = t2.`开始时间`
GROUP BY t1.`起始5G小区`,t1.`开始时间`;