SELECT 
    a.`开始时间`,
    CONCAT_WS('-', '460-00', a.`起始5G小区` DIV 4096, MOD(a.`起始5G小区`, 4096)) AS 'ECI',
    b.`VoNR语音通话总数`,
    b.`VoNR语音本端无线单通通话数`,
    b.`RTP上行期望包数`,
    b.`RTP上行丢包数`,
    b.`RTP上行丢包率`,
    b.`RTP下行期望包数`,
    b.`RTP下行丢包数`,
    b.`RTP下行丢包率`
FROM 
    `5gsaims业务起始小区指标分析` a
JOIN 
    `vonr媒体会话指标小区分析` b
ON 
    a.`开始时间` = b.`开始时间` 
    AND a.`起始5G小区` = b.`起呼NCI`
-- LIMIT 100
-- WHERE CONCAT_WS('-', '460-00', a.`起始5G小区` DIV 4096, MOD(a.`起始5G小区`, 4096)) = '460-00-12615753-2'
WHERE a.`开始时间` >='2026-06-19' AND a.`开始时间` < '2026-06-25'