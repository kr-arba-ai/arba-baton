-- 생각하는 정도는 모델마다 다르다. 모든 모델에 똑같이 쓰던 설정을 없애고, 모델마다 따로 정한 것을 `efforts`에 둔다.
delete from settings where key = 'effort';
update settings set value = value - 'effort' where key = 'options';

-- 그 호출에서 모델에 보낸 정도. 비어 있으면 보내지 않고 모델의 기본에 맡겼다는 뜻이다.
alter table model_calls add column effort text not null default '';
